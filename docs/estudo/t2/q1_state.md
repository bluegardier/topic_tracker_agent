# T2 · Q1: o que vai no State

**Pergunta:** monte a tabela `passo | lê | escreve` (triagem, novidade, resumo, conferência, crítico). O que fica no
state de uma história e no state do dia (`Send`)? Como os resultados paralelos se juntam? O `TopicSpec` nasce em
toda execução ou uma vez só?

**Status:** encerrada (2/3; o usuário pediu a resposta)

## Tentativas

1. (2026-12-28) Triagem lê `messages`, `intent`, `topic` (Divinity, Apex ou Traitors), `headline`, `summary`,
   `relevant`, `category`. Os três primeiros seriam o `TopicSpec`; o resto, uma classe nova.
   Comentário: acertou ao separar "o que é do tópico" de "o que é resultado da história", e `relevant` + `category`
   numa classe própria. Mas misturou dois fluxos (a conversa que cria o tópico × a execução diária) e as colunas
   "lê" e "escreve". `topic` não se classifica entre três: cada execução já é de um tópico. `headline` e `summary`
   são do resumo. Pista: refazer só a linha da triagem olhando o JSON de entrada em `docs/roadmap/t2_entregavel.md`.

2. (2026-12-28) Vem do banco o JSON com `story_id`; iterar em cada artigo de `articles`, lendo `story_id`, `day`,
   `key` e `title`; escrever `category` e "o que mais?".
   Comentário: o JSON é esse mesmo. Mas a triagem decide pela **história**, não por artigo: uma chamada com as
   manchetes juntas, não uma por artigo.

## Resposta detalhada

### Dois fluxos, dois grafos

| | Criar o tópico | Rodar o dia |
|---|---|---|
| Quando | uma vez por tópico (e quando você muda o pedido) | todo dia, para cada tópico |
| Tem conversa? | sim: `messages`, `intent`, confirmação humana (`interrupt`) | não |
| Sai | `TopicSpec` confirmado, gravado no banco (`core.topic`) | lista de `StoryUpdate` + contagem do escondido |

O `TopicSpec` é o **resultado** da conversa. `messages` e `intent` ficam no state do grafo de criação, não no
`TopicSpec`. A execução diária só lê o `TopicSpec` já guardado.

### Tabela `passo | lê | escreve` (execução diária, uma história)

| Passo | Lê | Escreve |
|---|---|---|
| triagem | `topic_spec`; manchetes da história (`articles[].title`, talvez o começo do `text`) | `triage`: `relevant`, `category`, `reason` |
| novidade | `topic_spec`; artigos com texto e `key`; `timeline` | `novelty`: rótulo + `new_facts` (texto, trecho, `key` da fonte, status) |
| resumo | `novelty.new_facts`; artigos; `triage.category` | `draft`: o `StoryUpdate` (headline, summary, sources, importance, confidence) |
| conferência (código) | `draft.new_facts`; textos dos artigos | `grounding_errors` |
| crítico | `draft`; `grounding_errors`; `timeline` | `critique` (aprovado? problemas) e `rounds + 1` |
| fim da história | tudo acima | `updates` (se entregue) ou `hidden` (misc, fora do tópico, repeat) |

`story_id`, `day` e `key` não servem para a triagem decidir: o `story_id` só liga o resultado à história, e o `key`
é usado depois, para citar a fonte. Em história grande (36 artigos na PAX East), mande só parte das manchetes
(ex.: as 10 primeiras, sem repetir). Quantas é uma decisão sua, medida no golden.

Exemplo de saída da triagem para a PAX East:
`{"relevant": true, "category": "oficial", "reason": "Larian anuncia data da primeira demonstração do novo Divinity"}`.
Para "Original Sin 2 ganha multiplayer": `{"relevant": false, "category": null, "reason": "jogo antigo da série, não o novo Divinity"}`.

### Dois níveis de state (`Send`)

```python
class TopicSpec(BaseModel):          # gravado no banco; vem do grafo de criação
    slug: str                        # "divinity"
    name: str                        # "Divinity (novo RPG da Larian)"
    entities: list[str]              # o que É o tópico: ["Divinity", "Larian Studios", "Swen Vincke"]
    exclusions: list[str]            # o que parece mas NÃO é: ["Divinity: Original Sin 2", "Baldur's Gate 3 sozinho"]
    interests: list[str]             # o que importa: ["data de lançamento", "gameplay", "plataformas"]

class Triage(BaseModel):             # saída estruturada da triagem
    relevant: bool
    category: Category | None        # None quando relevant = false
    reason: str

class StoryState(TypedDict):         # uma execução por história
    topic_spec: TopicSpec
    story: dict                      # o JSON com story_id, articles, timeline
    triage: Triage | None
    novelty: Novelty | None
    draft: StoryUpdate | None
    grounding_errors: list[str]
    critique: Critique | None
    rounds: int

class DayState(TypedDict):           # o grafo do dia
    topic_spec: TopicSpec
    day: date
    stories: list[dict]
    updates: Annotated[list[StoryUpdate], operator.add]   # reducer: cada história ACRESCENTA, ninguém sobrescreve
    hidden: Annotated[list[str], operator.add]            # "misc", "fora_do_topico", "repeat"; contados no fim
```

- O nó que distribui devolve `[Send("story", {"topic_spec": spec, "story": s}) for s in stories]`.
- Cada história roda no seu `StoryState` e termina devolvendo `{"updates": [draft]}` ou `{"hidden": ["misc"]}`.
- Sem o `Annotated[..., operator.add]`, 30 histórias em paralelo escrevendo `updates` dariam conflito (ou a última
  sobrescreveria as outras). O reducer é o que junta os ramos paralelos.

### Versão antiga × correta

- **Antiga** (`src/tracker/schemas.py`): `TopicSpec(messages: str)`; triagem lendo conversa e escrevendo
  headline/summary.
- **Correta:** `TopicSpec` com entidades, exclusões e interesses (resultado da conversa, gravado uma vez);
  `Triage` com `relevant`, `category`, `reason`; `StoryState` por história e `DayState` com reducer.
- **O que melhora:** a triagem fica uma chamada por história, testável sozinha contra `evals/t2/categorias.toml`;
  as exclusões do `TopicSpec` resolvem o caso Original Sin 2; o paralelo junta resultados sem perder nenhum.
