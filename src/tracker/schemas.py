"""Formatos de dados do T2: o que cada passo do workflow recebe e devolve.

Dois tipos de classe aparecem aqui:

- `BaseModel` (Pydantic) é um formulário que confere o preenchimento. Usado para a resposta do LLM: com
  `llm.with_structured_output(Triage)`, o LLM é obrigado a devolver os campos de `Triage`, e o Pydantic recusa
  se vier algo fora do formato (ex.: `"relevant": "talvez"`). As `description` dos campos vão junto para o LLM:
  são instruções curtas de preenchimento, então valem como parte do prompt.
- `TypedDict` é só o desenho de um dicionário. O LangGraph usa para o estado do grafo (`StoryState`, `DayState`).

Exemplo de ponta a ponta (Divinity, 14/12, história da PAX East):
    Triage(relevant=True, category="oficial", reason="Larian anuncia data do primeiro gameplay")
    Novelty(label="new", new_facts=[NewFact(text="Gameplay em 22/4/2027 na PAX East", ...)], reason="...")
    Summary(headline="Divinity terá 90 minutos de gameplay na PAX East", summary="...", importance="alta")
    StoryUpdate(...)  # montado pelo código juntando os três acima; confidence calculada pelo código
"""

import operator
import re
from datetime import date
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, field_validator, model_validator

# ---------------------------------------------------------------- vocabulário fixo

# As 7 categorias de `categories-v2` (regras em docs/agente/categorias.md).
Category = Literal["oficial", "rumor", "bastidores", "patch_notes", "andamento", "polemica", "misc"]
# Rótulo de novidade (regras em docs/agente/novidade.md).
NoveltyLabel = Literal["new", "update", "repeat"]
# De quem vem o fato: dito pela empresa/emissora/pessoa citada, ou vazamento/especulação.
FactStatus = Literal["confirmado", "rumor"]
Importance = Literal["alta", "media", "baixa"]
# Por que uma história não foi entregue (vira a linha "N notícias ocultas").
# reprovado = nenhum fato novo com prova (a conferência de fontes descartou todos); erro = falha técnica na história.
HiddenReason = Literal["fora_do_topico", "misc", "repeat", "reprovado", "erro", "sem_dados"]


# ---------------------------------------------------------------- ficha do tópico (grafo de criação)

# Edições do Google News em pt/en (as únicas línguas do projeto). Ver tracker.sources.google_news.EDITIONS.
Edition = Literal["pt", "en", "en-gb"]


def _clean(items: list[str]) -> list[str]:
    """Tira espaços, itens vazios e repetidos (sem diferenciar maiúsculas), mantendo a ordem."""
    out, seen = [], set()
    for item in items:
        item = " ".join(item.split())
        if item and item.casefold() not in seen:
            seen.add(item.casefold())
            out.append(item)
    return out


class SearchQuery(BaseModel):
    """Uma busca da coleta: um termo numa edição. Ex.: SearchQuery(edition="pt", term='"Divinity" Larian')."""

    edition: Edition = Field(description="Edição do Google News: pt (Brasil), en (EUA) ou en-gb (Reino Unido).")
    term: str = Field(min_length=2, description='Termo de busca, na sintaxe do Google News. Ex.: "Divinity" Larian.')

    @field_validator("term")
    @classmethod
    def _term(cls, v: str) -> str:
        v = " ".join(v.split())
        if re.search(r"\b(after|before|when):", v):
            raise ValueError("não use after:/before:/when: no termo; a coleta acrescenta a janela de datas sozinha")
        return v


class TopicSpec(BaseModel):
    """Ficha do tópico: resultado da conversa de criação, confirmada pelo usuário e gravada em core.topic.

    Exemplo: slug="divinity", name="Divinity (novo RPG da Larian)",
    entities=["Divinity", "Larian Studios", "Swen Vincke"], exclusions=["Divinity: Original Sin 2"],
    interests=["data de lançamento", "gameplay", "plataformas"],
    queries=[SearchQuery(edition="pt", term="Divinity Larian"), SearchQuery(edition="en", term="Divinity Larian")].

    O Pydantic garante o FORMATO (e aqui também o mínimo de cada campo). Ele não garante que a ficha está COMPLETA
    para coletar (`tracker.topic_spec.gaps`) nem que o usuário APROVOU (`tracker.topic_spec.save_spec`).
    Uma ficha sem `queries` é um rascunho válido (a conversa ainda está montando), mas não pode ser gravada.
    """

    slug: str = Field(pattern=r"^[a-z0-9_]{2,40}$", description="Identificador curto, minúsculo, sem acento: divinity.")
    name: str = Field(min_length=3, description="Nome do tópico como o usuário lê, com o que o distingue.")
    entities: list[str] = Field(min_length=1, description="O que é o tópico: o nome, a empresa, as pessoas centrais.")
    exclusions: list[str] = Field(default_factory=list, description="O que parece mas não é (para a triagem).")
    interests: list[str] = Field(default_factory=list, description="O que mais interessa ao usuário.")
    queries: list[SearchQuery] = Field(default_factory=list, description="Buscas da coleta, ao menos uma por língua.")
    exclude_terms: list[str] = Field(default_factory=list,
                                     description="Palavras tiradas da busca (-termo). Só quando o nome é ambíguo.")

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("entities", "exclusions", "interests", "exclude_terms")
    @classmethod
    def _lists(cls, v: list[str]) -> list[str]:
        return _clean(v)

    @field_validator("queries")
    @classmethod
    def _queries(cls, v: list[SearchQuery]) -> list[SearchQuery]:
        return list({(q.edition, q.term.casefold()): q for q in v}.values())

    @model_validator(mode="after")
    def _consistent(self) -> "TopicSpec":
        """Contradições que nenhuma conversa deveria aprovar."""
        if not self.entities:
            raise ValueError("entities ficou vazia depois da limpeza: diga o que é o tópico")
        both = {e.casefold() for e in self.entities} & {x.casefold() for x in self.exclusions}
        if both:
            raise ValueError(f"o mesmo item está em entities e em exclusions: {sorted(both)}")
        for q in self.queries:
            words = q.term.casefold()
            for t in self.exclude_terms:
                if t.casefold() in words:
                    raise ValueError(f"a busca {q.term!r} contém a exclusão {t!r}: ela nunca traria nada")
        return self


# ---------------------------------------------------------------- respostas do LLM, passo a passo

class Triage(BaseModel):
    """Resposta da triagem para UMA história (todas as manchetes dela de uma vez).

    PAX East: relevant=True, category="oficial".
    "Original Sin 2 ganha multiplayer": relevant=False, category=None (está nas exclusões do tópico).
    """

    relevant: bool = Field(description="A história é deste tópico? Use as entidades e as exclusões do tópico.")
    category: Category | None = Field(description="Tipo de notícia. Vazio (null) quando relevant = false.")
    reason: str = Field(description="Uma frase explicando a decisão.")


class NewFact(BaseModel):
    """Um fato novo, com a prova: o trecho copiado do artigo e de qual artigo ele saiu.

    Exemplo: text="Primeira demonstração de gameplay em 22/4/2027, na PAX East.",
    quote="The Divinity gameplay reveal will occur on April 22, 2027", source="3", status="confirmado".
    A conferência de fontes (código) checa se `quote` existe mesmo no texto do artigo `source`.
    """

    text: str = Field(description="O fato em uma frase, em português.")
    quote: str = Field(description="Trecho copiado do artigo, sem alterar uma palavra, que comprova o fato.")
    # O LLM cita o número da caixa <article n="3">, não a chave gn:CBMi... (200 caracteres: erro de cópia certo).
    # O código troca o número pela chave (tracker.grounding.resolve_source) antes de gravar.
    source: str = Field(description='Número do artigo de onde o trecho foi copiado, como em <article n="3"> (ex.: "3").')
    status: FactStatus = Field(description="confirmado (dito pela empresa ou pessoa citada) ou rumor (vazamento, especulação).")


class Novelty(BaseModel):
    """Resposta da etapa de novidade: a história traz algo que ainda não está na linha do tempo?

    PAX East (14/12): label="new", três fatos novos.
    Matéria de 4/12 recontando o documentário de 3/12: label="repeat", new_facts=[].
    """

    # Ordem dos campos = ordem em que o LLM escreve: primeiro procura os fatos novos, depois decide o rótulo a partir
    # deles. Com o rótulo primeiro, ele decidiria antes de olhar e depois procuraria fatos que justificassem.
    new_facts: list[NewFact] = Field(default_factory=list, description="Só os fatos principais que NÃO estão na linha do tempo. Vazio se não houver nenhum.")
    label: NoveltyLabel = Field(description="repeat = nenhum fato novo; update = fatos novos sobre um acontecimento que já está na linha do tempo; new = fatos novos sobre um acontecimento que não está.")
    reason: str = Field(description="Uma frase explicando a decisão.")


# ---------------------------------------------------------------- novidade v4 (extrair por matéria e consolidar)

class Claim(BaseModel):
    """Um fato de UMA matéria, sem comparar com nada (etapa de extração da novidade v4). O número da matéria vem do
    código, não do LLM."""

    text: str = Field(description="O fato numa frase completa, em português, dizendo de quem ou de quê se trata.")
    quote: str = Field(description="Trecho copiado da manchete ou do texto, sem alterar uma palavra, que comprova o fato.")
    status: FactStatus = Field(description="confirmado (dito pela empresa ou pessoa identificada) ou rumor (vazamento, especulação).")


class ArticleClaims(BaseModel):
    claims: list[Claim] = Field(default_factory=list, description="Todos os fatos sobre o tópico nesta matéria, um por item. Vazio se não houver.")


VerdictKind = Literal["novo_acontecimento", "muda_item", "ja_entregue", "detalhe", "opiniao", "duplicata"]


class ClaimVerdict(BaseModel):
    id: str = Field(description='Id do candidato, como "c3".')
    verdict: VerdictKind = Field(description="O veredito deste candidato.")
    duplicate_of: str | None = Field(default=None, description='Só para duplicata: o id do candidato que fica, como "c1".')


class Consolidation(BaseModel):
    """Etapa de consolidação da novidade v4: um veredito por candidato. O rótulo new/update/repeat sai em código."""

    verdicts: list[ClaimVerdict] = Field(description="Um veredito para CADA candidato, na ordem da lista.")
    reason: str = Field(description="Uma frase explicando a decisão, com as dúvidas.")


class Summary(BaseModel):
    """O que o LLM escreve no passo de resumo. O resto do `StoryUpdate` já veio dos passos anteriores."""

    headline: str = Field(description="Manchete própria, em português, com o fato principal.")
    summary: str = Field(description="De uma a três frases, em português, só com os fatos novos.")
    importance: Importance = Field(description="alta: muda os planos do leitor; media: novidade concreta menor; baixa: detalhe ou rumor fraco.")
    # Sem `confidence` aqui: número de 0 a 1 inventado por LLM é mal calibrado. O código calcula a partir dos fatos
    # (confirmado × rumor, fonte oficial, conferência de fontes): tracker.grounding.fact_confidence.


class Critique(BaseModel):
    """Parecer do crítico sobre o `StoryUpdate` antes da entrega.

    Exemplo: approved=False, problems=["O fato 'lança em 2027' não aparece no trecho citado"].
    """

    approved: bool = Field(description="true se pode entregar como está.")
    problems: list[str] = Field(default_factory=list, description="Cada problema em uma frase. Vazio se aprovado.")


# ---------------------------------------------------------------- o que é entregue

class StoryUpdate(BaseModel):
    """Uma notícia entregue ao usuário. O código monta juntando Triage + Novelty + Summary (o LLM não reescreve
    o que já foi decidido antes)."""

    story_id: int                         # liga a entrega à história do banco (core.story)
    headline: str
    summary: str
    new_facts: list[NewFact]
    sources: list[str]                    # keys dos artigos citados nos fatos
    category: Category
    novelty: Literal["new", "update"]     # repeat nunca é entregue
    importance: Importance
    confidence: float = Field(ge=0, le=1)
    # False só no caminho seguro de falha técnica da novidade: manchetes cruas, sem fatos conferidos.
    verified: bool = True


# ---------------------------------------------------------------- estado do grafo diário

class StoryState(TypedDict):
    """A ficha de UMA história, preenchida passo a passo (uma execução por história, via Send)."""

    topic_spec: TopicSpec
    story: dict                           # o JSON da história: story_id, articles, timeline (docs/roadmap/t2_entregavel.md)
    triage: Triage | None                 # preenchido pela triagem
    novelty: Novelty | None               # preenchido pela novidade
    draft: StoryUpdate | None             # preenchido pelo resumo (e reescrito se o crítico reprovar)
    grounding_errors: list[str]           # preenchido pela conferência de fontes (código)
    critique: Critique | None             # preenchido pelo crítico
    rounds: int                           # quantas vezes o crítico já avaliou; para o vaivém não ser infinito
    hidden_reason: HiddenReason | None    # preenchido quando a história sai do caminho (não é entregue)
    warnings: Annotated[list[str], operator.add]  # caminhos seguros tomados por falha técnica (tracker.node_errors)


class DayState(TypedDict):
    """O quadro do dia de UM tópico. `updates` e `hidden` são caixas que juntam o resultado de todas as histórias.

    `Annotated[..., operator.add]` (reducer): cada história ACRESCENTA o seu resultado em vez de substituir.
    Ex.: [] + [pax_east] + [] -> [pax_east]; hidden: [] + ["fora_do_topico"] + ["repeat"] -> os dois.
    """

    topic_spec: TopicSpec
    day: date
    stories: list[dict]
    updates: Annotated[list[StoryUpdate], operator.add]
    hidden: Annotated[list[HiddenReason], operator.add]
    errors: Annotated[list[str], operator.add]   # falhas técnicas, uma por história (a história vai para hidden "erro")
    warnings: Annotated[list[str], operator.add]  # histórias entregues por um caminho seguro (falha técnica)
    failures: Annotated[list[dict], operator.add]  # as mesmas falhas de `errors`, estruturadas (agent.run_error)
