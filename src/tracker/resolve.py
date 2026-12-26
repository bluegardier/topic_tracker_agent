"""Resolve o link do Google News para a URL do veículo e grava em raw.gnews_link.

Duas requisições ao Google por artigo (página do artigo + batchexecute; ver tracker.sources.google_news).
Opcional e caro (~2,3 s por artigo, 429 se acelerar): o artigo existe sem URL (chave gn_id) e só precisa dela
para baixar o texto ou fundir com outra fonte. Por isso roda com limite e, no futuro, só no que passar das camadas
baratas do dedup. Falha conta tentativa; depois de `max_attempts` o id desiste.
"""

import logging
from collections import Counter

import psycopg

from tracker.collect import google_client
from tracker.http import PoliteClient
from tracker.sources import google_news
from tracker.sources.items import SourceError

log = logging.getLogger(__name__)


def pending_ids(conn: psycopg.Connection, limit: int, topic_id: int | None = None, max_attempts: int = 3,
                only_gn_ids: list[str] | None = None) -> list[str]:
    """Artigos do Google ainda sem URL, mais recentes primeiro, que não esgotaram as tentativas."""
    rows = conn.execute(
        """
        SELECT a.gn_id
        FROM core.article a
        LEFT JOIN raw.gnews_link g ON g.gn_id = a.gn_id
        WHERE a.canonical_url IS NULL
          AND (g.gn_id IS NULL OR (g.resolved_url IS NULL AND g.attempts < %(max)s))
          AND (%(topic)s::int IS NULL OR EXISTS (
                SELECT 1 FROM core.article_sighting s WHERE s.article_id = a.article_id AND s.topic_id = %(topic)s))
          AND (%(only)s::text[] IS NULL OR a.gn_id = ANY(%(only)s))
        ORDER BY a.first_seen_at DESC, a.article_id
        LIMIT %(limit)s
        """,
        {"max": max_attempts, "topic": topic_id, "limit": limit, "only": only_gn_ids},
    ).fetchall()
    return [r[0] for r in rows]


def resolve_one(client: PoliteClient, gn_id: str) -> str:
    page = client.get(google_news.article_page_url(gn_id))
    if not page.ok or page.text is None:
        raise SourceError(f"página do artigo: {page.error or page.status}")
    ts, sg = google_news.parse_decoding_params(page.text)
    res = client.post(
        google_news.BATCHEXECUTE_URL,
        content=google_news.batchexecute_body(gn_id, ts, sg),
        headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
    )
    if not res.ok or res.text is None:
        raise SourceError(f"batchexecute: {res.error or res.status}")
    return google_news.parse_batchexecute(res.text)


def save(conn: psycopg.Connection, gn_id: str, url: str | None, error: str | None, commit: bool = True) -> None:
    conn.execute(
        """
        INSERT INTO raw.gnews_link (gn_id, resolved_url, error)
        VALUES (%s, %s, %s)
        ON CONFLICT (gn_id) DO UPDATE SET
            resolved_url = EXCLUDED.resolved_url, error = EXCLUDED.error,
            attempts = raw.gnews_link.attempts + 1, last_attempt_at = now()
        """,
        (gn_id, url, error),
    )
    if commit:
        conn.commit()


def resolve(conn: psycopg.Connection, limit: int = 500, topic_id: int | None = None,
            client: PoliteClient | None = None, only_gn_ids: list[str] | None = None) -> Counter:
    client = client or google_client()
    stats: Counter = Counter()
    ids = pending_ids(conn, limit, topic_id, only_gn_ids=only_gn_ids)
    log.info("%d link(s) do Google News para resolver", len(ids))
    for i, gn_id in enumerate(ids, 1):
        try:
            url = resolve_one(client, gn_id)
            save(conn, gn_id, url, None)
            stats["ok"] += 1
        except SourceError as exc:
            save(conn, gn_id, None, str(exc)[:500])
            stats["error"] += 1
            log.warning("gn_id %s…: %s", gn_id[:20], exc)
        if i % 50 == 0:
            log.info("%d/%d resolvidos (%s)", i, len(ids), dict(stats))
    return stats
