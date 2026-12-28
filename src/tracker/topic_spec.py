"""Ficha do tópico (TopicSpec): completude, aprovação e banco. Camada de dados do grafo de conversa (T2, passo 1).

Três garantias, três lugares (docs/agente/conversa_topico.md):
- **formato**: o Pydantic, em `tracker.schemas.TopicSpec` (tipos, mínimos, limpeza, contradições);
- **completude**: `gaps(spec)`, o que falta para a ficha funcionar. Uma lacuna `blocking` impede gravar; as outras
  são perguntas para o usuário ("o Original Sin 2 entra?");
- **aprovação**: `save_spec(..., approved=True)`. Sem o "sim" explícito do usuário, nada é gravado.

`validation_problems(erro)` traduz um `ValidationError` em frases curtas, para devolver ao LLM ("corrija isto") ou
ao usuário, em vez de derrubar a conversa.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

import psycopg
from pydantic import ValidationError

from tracker.schemas import SearchQuery, TopicSpec
from tracker.topics import Topic, add_topic, get_topic

LANGUAGE_OF = {"pt": "pt", "en": "en", "en-gb": "en"}
LANGUAGE_NAMES = {"pt": "português", "en": "inglês"}


@dataclass(frozen=True)
class Gap:
    field: str
    message: str
    blocking: bool  # True: não dá para gravar; False: vale perguntar ao usuário, mas ele pode seguir sem


class NotApproved(Exception):
    """Tentativa de gravar uma ficha sem a aprovação explícita do usuário."""


class IncompleteSpec(Exception):
    def __init__(self, gaps: list[Gap]):
        self.gaps = gaps
        super().__init__("; ".join(g.message for g in gaps))


def validation_problems(error: ValidationError) -> list[str]:
    """Erros do Pydantic em frases: 'slug: ...'. Para o LLM corrigir ou para mostrar ao usuário."""
    out = []
    for e in error.errors():
        where = ".".join(str(x) for x in e["loc"]) or "ficha"
        msg = e["msg"].removeprefix("Value error, ")
        out.append(f"{where}: {msg}")
    return out


def gaps(spec: TopicSpec, taken_slugs: set[str] | frozenset[str] = frozenset()) -> list[Gap]:
    """O que falta na ficha. `taken_slugs`: slugs que já existem no banco (para um tópico NOVO)."""
    out = []
    if spec.slug in taken_slugs:
        out.append(Gap("slug", f"já existe um tópico {spec.slug!r}: escolha outro nome ou atualize o existente", True))
    if not spec.queries:
        out.append(Gap("queries", "nenhuma busca: a coleta não teria o que procurar", True))
    langs = {LANGUAGE_OF[q.edition] for q in spec.queries}
    for lang, name in LANGUAGE_NAMES.items():
        if spec.queries and lang not in langs:
            out.append(Gap("queries", f"nenhuma busca em {name}: notícias em {name} não vão chegar. Quer incluir?",
                           False))
    if not spec.exclusions:
        out.append(Gap("exclusions", "nenhuma exclusão: existe algo parecido que não deve entrar (um jogo antigo da "
                       "série, outro programa com o mesmo nome)?", False))
    if not spec.interests:
        out.append(Gap("interests", "nenhum interesse: o que mais importa para você neste tópico?", False))
    return out


def blocking(spec: TopicSpec, taken_slugs: set[str] | frozenset[str] = frozenset()) -> list[Gap]:
    return [g for g in gaps(spec, taken_slugs) if g.blocking]


def taken_slugs(conn: psycopg.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT slug FROM core.topic")}


def save_spec(conn: psycopg.Connection, spec: TopicSpec, *, approved: bool, request: str | None = None,
              replace: bool = False, origin: str = "conversa") -> Topic:
    """Grava a ficha em core.topic + core.topic_query. Precisa de um usuário que escreve em core (ingestor_rw).

    `approved` precisa ser True: só a resposta explícita do usuário ("sim") deve chegar aqui com True; o LLM nunca
    decide isso sozinho. `replace=True` atualiza um tópico existente (senão slug repetido é lacuna bloqueante).
    Não faz commit: quem chama decide.
    """
    if approved is not True:
        raise NotApproved("a ficha só é gravada com a aprovação explícita do usuário")
    missing = blocking(spec, set() if replace else taken_slugs(conn))
    if missing:
        raise IncompleteSpec(missing)
    topic = add_topic(conn, spec.slug, spec.name, [(q.edition, q.term) for q in spec.queries],
                      exclude_terms=spec.exclude_terms, request=request)
    conn.execute(
        """
        UPDATE core.topic SET entities = %s, exclusions = %s, interests = %s,
                              spec_approved_at = now(), spec_origin = %s
        WHERE topic_id = %s
        """,
        (spec.entities, spec.exclusions, spec.interests, origin, topic.topic_id),
    )
    return get_topic(conn, spec.slug)


def load_spec(conn: psycopg.Connection, slug: str) -> TopicSpec:
    """A ficha aprovada de um tópico. LookupError se o tópico não existe ou não tem ficha aprovada."""
    row = conn.execute(
        "SELECT topic_id, name, entities, exclusions, interests, exclude_terms, spec_approved_at "
        "FROM core.topic WHERE slug = %s", (slug,)).fetchone()
    if row is None:
        raise LookupError(f"tópico não encontrado: {slug}")
    topic_id, name, entities, exclusions, interests, exclude_terms, approved_at = row
    if approved_at is None:
        raise LookupError(f"o tópico {slug} não tem ficha aprovada: rode `tracker.cli topic-spec-import` ou a conversa")
    queries = [SearchQuery(edition=e, term=t) for e, t in conn.execute(
        "SELECT edition, term FROM core.topic_query WHERE topic_id = %s ORDER BY edition, term", (topic_id,))
        if e in LANGUAGE_OF]
    return TopicSpec(slug=slug, name=name, entities=entities, exclusions=exclusions, interests=interests,
                     queries=queries, exclude_terms=exclude_terms)


def import_specs(conn: psycopg.Connection, path: Path) -> list[str]:
    """Importa as fichas do arquivo de avaliação para tópicos que já existem, mantendo as buscas e exclusões de
    busca atuais (o arquivo não as tem). Marca `spec_origin = 'arquivo'`. Uso único, para os tópicos do T0."""
    done = []
    for raw in tomllib.loads(path.read_text(encoding="utf-8"))["topic"]:
        topic = get_topic(conn, raw["slug"])
        spec = TopicSpec(**raw, queries=[SearchQuery(edition=e, term=t) for e, t in topic.queries if e in LANGUAGE_OF],
                         exclude_terms=topic.exclude_terms)
        save_spec(conn, spec, approved=True, request=topic.request, replace=True, origin="arquivo")
        done.append(spec.slug)
    return done
