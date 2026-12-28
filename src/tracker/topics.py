"""Tópicos acompanhados (core.topic) e suas buscas por edição (core.topic_query). No T0 são criados pela CLI."""

from dataclasses import dataclass, field

import psycopg

from tracker.sources.google_news import EDITIONS


@dataclass
class Topic:
    topic_id: int
    slug: str
    name: str
    request: str | None
    exclude_terms: list[str]
    active: bool
    queries: list[tuple[str, str]]  # (edição, termo)
    official: list[tuple[str, str]] = field(default_factory=list)  # (fonte, ref), ex.: ("steam", "1172470")

    @property
    def editions(self) -> list[str]:
        return sorted({e for e, _ in self.queries})


def expand_queries(terms: list[str], editions: list[str], edition_terms: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    """Termos gerais × edições + termos só de uma edição, sem repetição, em ordem estável."""
    out: list[tuple[str, str]] = []
    for pair in [(e, t) for e in editions for t in terms] + list(edition_terms or []):
        if pair[0] not in EDITIONS:
            raise ValueError(f"edição desconhecida: {pair[0]} (conhecidas: {', '.join(EDITIONS)})")
        if pair not in out:
            out.append(pair)
    if not out:
        raise ValueError("o tópico precisa de pelo menos uma busca")
    return out


def add_topic(
    conn: psycopg.Connection,
    slug: str,
    name: str,
    queries: list[tuple[str, str]],
    exclude_terms: list[str] | None = None,
    request: str | None = None,
) -> Topic:
    """Cria o tópico ou atualiza a configuração dele se o slug já existe. As buscas são substituídas."""
    (topic_id,) = conn.execute(
        """
        INSERT INTO core.topic (slug, name, request, exclude_terms) VALUES (%s, %s, %s, %s)
        ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, request = EXCLUDED.request,
                                         exclude_terms = EXCLUDED.exclude_terms
        RETURNING topic_id
        """,
        (slug, name, request, exclude_terms or []),
    ).fetchone()
    conn.execute("DELETE FROM core.topic_query WHERE topic_id = %s", (topic_id,))
    for edition, term in queries:
        conn.execute("INSERT INTO core.topic_query (topic_id, edition, term) VALUES (%s, %s, %s)", (topic_id, edition, term))
    return get_topic(conn, slug)


def list_topics(conn: psycopg.Connection, active_only: bool = False) -> list[Topic]:
    rows = conn.execute(
        """
        SELECT t.topic_id, t.slug, t.name, t.request, t.exclude_terms, t.active,
               coalesce(array_agg(ARRAY[q.edition, q.term] ORDER BY q.edition, q.term) FILTER (WHERE q.term IS NOT NULL), '{}')
        FROM core.topic t LEFT JOIN core.topic_query q USING (topic_id)
        WHERE t.active OR NOT %s
        GROUP BY t.topic_id ORDER BY t.slug
        """,
        (active_only,),
    ).fetchall()
    official: dict[int, list[tuple[str, str]]] = {}
    for topic_id, source, ref in conn.execute("SELECT topic_id, source, ref FROM core.topic_source ORDER BY 1, 2, 3"):
        official.setdefault(topic_id, []).append((source, ref))
    return [Topic(*r[:6], queries=[(e, t) for e, t in r[6]], official=official.get(r[0], [])) for r in rows]


def add_official_source(conn: psycopg.Connection, slug: str, source: str, ref: str) -> Topic:
    """Liga uma fonte oficial ao tópico (idempotente)."""
    topic = get_topic(conn, slug)
    conn.execute("INSERT INTO core.topic_source (topic_id, source, ref) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                 (topic.topic_id, source, ref))
    return get_topic(conn, slug)


def get_topic(conn: psycopg.Connection, slug: str) -> Topic:
    for t in list_topics(conn):
        if t.slug == slug:
            return t
    raise LookupError(f"tópico não encontrado: {slug}")


def delete_topic(conn: psycopg.Connection, slug: str) -> dict[str, int]:
    """Apaga o tópico e tudo que só ele trouxe: buscas, aparições, artigos sem outro tópico, páginas e links."""
    topic = get_topic(conn, slug)
    t = {"topic": topic.topic_id}
    only_this = """
        SELECT a.article_id FROM core.article a
        WHERE EXISTS (SELECT 1 FROM core.article_sighting s WHERE s.article_id = a.article_id AND s.topic_id = %(topic)s)
          AND NOT EXISTS (SELECT 1 FROM core.article_sighting s WHERE s.article_id = a.article_id AND s.topic_id <> %(topic)s)
    """
    conn.execute(f"CREATE TEMP TABLE _gone ON COMMIT DROP AS {only_this}", t)
    counts = {}
    counts["sightings"] = conn.execute("DELETE FROM core.article_sighting WHERE topic_id = %(topic)s", t).rowcount
    counts["gnews_links"] = conn.execute(
        "DELETE FROM raw.gnews_link g USING core.article a, _gone x WHERE a.article_id = x.article_id AND g.gn_id = a.gn_id"
    ).rowcount
    urls = "SELECT a.url FROM core.article a JOIN _gone x USING (article_id)"
    conn.execute("UPDATE core.article SET page_id = NULL WHERE article_id IN (SELECT article_id FROM _gone)")
    counts["pages"] = conn.execute(f"DELETE FROM raw.page WHERE url IN ({urls})").rowcount
    counts["articles"] = conn.execute("DELETE FROM core.article WHERE article_id IN (SELECT article_id FROM _gone)").rowcount
    counts["fetches"] = conn.execute("DELETE FROM raw.fetch WHERE topic_id = %(topic)s", t).rowcount
    conn.execute("DELETE FROM core.topic WHERE topic_id = %(topic)s", t)
    return counts


def delete_editions(conn: psycopg.Connection, editions: list[str]) -> dict[str, int]:
    """Apaga o que veio de buscas nessas edições do Google News (ex.: ja, zh-tw), em todos os tópicos.

    Artigo que também apareceu em outra edição fica (o `transform` seguinte recalcula idioma e datas);
    artigo que só apareceu nelas some, com link do Google e página. As buscas dessas edições saem dos tópicos.
    """
    e = {"editions": list(editions)}
    counts = {}
    counts["sightings"] = conn.execute(
        """
        DELETE FROM core.article_sighting s USING raw.fetch f
        WHERE f.fetch_id = s.fetch_id AND f.edition = ANY(%(editions)s)
        """,
        e,
    ).rowcount
    conn.execute(
        """
        CREATE TEMP TABLE _gone ON COMMIT DROP AS
        SELECT a.article_id FROM core.article a
        WHERE NOT EXISTS (SELECT 1 FROM core.article_sighting s WHERE s.article_id = a.article_id)
        """
    )
    counts["gnews_links"] = conn.execute(
        "DELETE FROM raw.gnews_link g USING core.article a, _gone x WHERE a.article_id = x.article_id AND g.gn_id = a.gn_id"
    ).rowcount
    urls = "SELECT a.url FROM core.article a JOIN _gone x USING (article_id)"
    conn.execute("UPDATE core.article SET page_id = NULL WHERE article_id IN (SELECT article_id FROM _gone)")
    counts["pages"] = conn.execute(f"DELETE FROM raw.page WHERE url IN ({urls})").rowcount
    counts["articles"] = conn.execute("DELETE FROM core.article WHERE article_id IN (SELECT article_id FROM _gone)").rowcount
    conn.execute("DROP TABLE _gone")
    counts["fetches"] = conn.execute("DELETE FROM raw.fetch WHERE edition = ANY(%(editions)s)", e).rowcount
    counts["queries"] = conn.execute("DELETE FROM core.topic_query WHERE edition = ANY(%(editions)s)", e).rowcount
    return counts
