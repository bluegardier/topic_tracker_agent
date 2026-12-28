"""Transformação raw -> core. Idempotente: rodar de novo não duplica nada; `full` reprocessa tudo a partir de raw.

Passos:
1. Aparições: cada item de cada raw.fetch válido vira uma linha em core.article_sighting.
2. Resoluções: artigo do Google cujo link foi resolvido ganha URL canônica (ou é fundido no que já a tem).
3. Ligação: cada aparição vira artigo, pela URL canônica ou, no Google ainda não resolvido, pelo gn_id.
4. Agregados do artigo a partir das aparições (datas, veículo, idioma, se é oficial).
5. Texto da própria fonte (Steam), sem baixar página.
6. Texto: a página mais recente em raw.page de cada artigo pendente é extraída com trafilatura.
"""

import json
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import date

import psycopg
import trafilatura

from tracker.sources import gdelt, google_news, steam
from tracker.sources.items import FeedItem, SourceError
from tracker.urls import canonicalize_url, domain_of

log = logging.getLogger(__name__)

MIN_TEXT_CHARS = 300


def parse_body(source: str, body: str, edition: str) -> list[FeedItem]:
    if source == "google_news":
        return google_news.parse_rss(body, google_news.language_of(edition))
    if source == "steam":
        return steam.parse_json(body)
    return gdelt.parse_json(body)


def load_sightings(conn: psycopg.Connection, full: bool) -> Counter:
    stats: Counter = Counter()
    fetches = conn.execute(
        """
        SELECT f.fetch_id, f.source, f.topic_id, f.edition, f.body, f.fetched_at
        FROM raw.fetch f
        WHERE f.error IS NULL AND f.body IS NOT NULL
          AND (%s OR NOT EXISTS (SELECT 1 FROM core.article_sighting s WHERE s.fetch_id = f.fetch_id))
        ORDER BY f.fetch_id
        """,
        (full,),
    ).fetchall()
    for fetch_id, source, topic_id, edition, body, fetched_at in fetches:
        try:
            items = parse_body(source, body, edition)
        except SourceError as exc:
            log.warning("fetch %s não parseia: %s", fetch_id, exc)
            stats["fetch_unparseable"] += 1
            continue
        seen_keys: set[str] = set()
        for it in items:
            if it.item_key in seen_keys:
                continue
            seen_keys.add(it.item_key)
            conn.execute(
                """
                INSERT INTO core.article_sighting (fetch_id, item_key, source, topic_id, gn_id, reported_url,
                    reported_title, reported_source, reported_domain, reported_published_at, reported_language, fetched_at,
                    reported_text)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (fetch_id, item_key) DO NOTHING
                """,
                (fetch_id, it.item_key, source, topic_id, it.gn_id, it.url, it.title, it.source_name, it.domain,
                 it.published_at, it.language, fetched_at, it.text),
            )
            stats["sightings"] += 1
        stats["fetches"] += 1
    return stats


def _find(conn: psycopg.Connection, column: str, value: str | None) -> int | None:
    if value is None:
        return None
    row = conn.execute(f"SELECT article_id FROM core.article WHERE {column} = %s", (value,)).fetchone()
    return row[0] if row else None


def apply_resolutions(conn: psycopg.Connection) -> Counter:
    """Artigo do Google ainda sem URL cujo link foi resolvido: ganha a URL canônica, ou é fundido no artigo que
    já tem essa URL (ex.: a mesma matéria veio pelo GDELT ou por outra edição do Google)."""
    stats: Counter = Counter()
    rows = conn.execute(
        """
        SELECT a.article_id, g.resolved_url
        FROM core.article a JOIN raw.gnews_link g ON g.gn_id = a.gn_id
        WHERE a.canonical_url IS NULL AND g.resolved_url IS NOT NULL
        """
    ).fetchall()
    for article_id, url in rows:
        try:
            canonical = canonicalize_url(url)
        except ValueError:
            stats["bad_url"] += 1
            continue
        other = _find(conn, "canonical_url", canonical)
        if other is None:
            conn.execute(
                "UPDATE core.article SET canonical_url = %s, url = %s, domain = %s, updated_at = now() WHERE article_id = %s",
                (canonical, url, domain_of(url), article_id),
            )
            stats["resolved"] += 1
        else:
            conn.execute("UPDATE core.article_sighting SET article_id = %s WHERE article_id = %s", (other, article_id))
            (gn_id,) = conn.execute("DELETE FROM core.article WHERE article_id = %s RETURNING gn_id", (article_id,)).fetchone()
            conn.execute("UPDATE core.article SET gn_id = coalesce(gn_id, %s) WHERE article_id = %s", (gn_id, other))
            stats["merged"] += 1
    return stats


def link_articles(conn: psycopg.Connection) -> Counter:
    """Liga cada aparição a um artigo. GDELT: pela URL canônica. Google: pela URL resolvida, se houver;
    senão pelo gn_id (o artigo existe antes da resolução, com canonical_url NULL)."""
    stats: Counter = Counter()
    rows = conn.execute(
        """
        SELECT s.fetch_id, s.item_key, s.source, s.gn_id, s.reported_url, g.resolved_url,
               s.reported_title, s.reported_source, s.reported_domain, s.reported_language, s.fetched_at
        FROM core.article_sighting s
        LEFT JOIN raw.gnews_link g ON g.gn_id = s.gn_id
        WHERE s.article_id IS NULL
        ORDER BY s.fetched_at
        """
    ).fetchall()
    for (fetch_id, item_key, source, gn_id, reported_url, resolved_url,
         title, source_name, reported_domain, language, fetched_at) in rows:
        url = resolved_url if source == "google_news" else reported_url
        canonical = None
        if url is not None:
            try:
                canonical = canonicalize_url(url)
            except ValueError:
                stats["bad_url"] += 1
                if source != "google_news":
                    continue
                url = None
        article_id = _find(conn, "canonical_url", canonical) or _find(conn, "gn_id", gn_id)
        if article_id is None:
            (article_id,) = conn.execute(
                """
                INSERT INTO core.article (canonical_url, gn_id, url, domain, source_name, title, language, first_seen_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING article_id
                """,
                (canonical, gn_id, url or reported_url, domain_of(url) if url else (reported_domain or "?"),
                 source_name, title, language, fetched_at),
            ).fetchone()
            stats["new_article"] += 1
        conn.execute(
            "UPDATE core.article_sighting SET article_id = %s WHERE fetch_id = %s AND item_key = %s",
            (article_id, fetch_id, item_key),
        )
        stats["linked"] += 1
    return stats


def refresh_aggregates(conn: psycopg.Connection) -> int:
    """Datas, veículo e idioma a partir das aparições. Prefere o Google News (pubDate, nome do veículo e manchete limpa).

    Idioma = o da primeira aparição (o mesmo critério da inserção); muda se aparições forem apagadas."""
    cur = conn.execute(
        """
        UPDATE core.article a SET
            published_at  = coalesce(agg.official_pub, agg.gn_pub, agg.gd_seen),
            official      = agg.official_pub IS NOT NULL,
            first_seen_at = agg.first_seen,
            source_name   = coalesce(agg.gn_source, a.source_name),
            title         = coalesce(nullif(agg.gn_title, ''), nullif(a.title, ''), agg.any_title),
            language      = coalesce(agg.first_language, a.language),
            updated_at    = now()
        FROM (
            SELECT article_id,
                   min(reported_published_at) FILTER (WHERE source = 'google_news') AS gn_pub,
                   min(reported_published_at) FILTER (WHERE source = 'gdelt')       AS gd_seen,
                   min(reported_published_at) FILTER (WHERE source = 'steam')       AS official_pub,
                   min(fetched_at)                                                   AS first_seen,
                   (array_agg(reported_source ORDER BY fetched_at) FILTER (WHERE source = 'google_news'))[1] AS gn_source,
                   (array_agg(reported_title ORDER BY fetched_at) FILTER (WHERE source = 'google_news'))[1]  AS gn_title,
                   max(reported_title)                                               AS any_title,
                   (array_agg(reported_language ORDER BY fetched_at) FILTER (WHERE reported_language IS NOT NULL))[1]
                                                                                     AS first_language
            FROM core.article_sighting
            WHERE article_id IS NOT NULL
            GROUP BY article_id
        ) agg
        WHERE agg.article_id = a.article_id
        """
    )
    return cur.rowcount


@dataclass
class Extraction:
    status: str
    text: str | None
    page_date: date | None


def extract_text(html: str | None, url: str, http_status: int | None, error: str | None) -> Extraction:
    """Status e texto de uma página baixada."""
    if error == "robots":
        return Extraction("blocked_robots", None, None)
    if error == "not_html":
        return Extraction("not_html", None, None)
    if (error and error.startswith(("network", "too_large"))) or http_status is None:
        return Extraction("network", None, None)
    if http_status != 200 or not html:
        return Extraction("http_error", None, None)
    raw = trafilatura.extract(html, url=url, output_format="json", with_metadata=True, favor_precision=True)
    if not raw:
        return Extraction("empty", None, None)
    data = json.loads(raw)
    text = (data.get("text") or "").strip()
    page_date = None
    if data.get("date"):
        try:
            page_date = date.fromisoformat(data["date"][:10])
        except ValueError:
            pass
    if len(text) < MIN_TEXT_CHARS:
        return Extraction("empty", text or None, page_date)
    return Extraction("ok", text, page_date)


def extract_pages(conn: psycopg.Connection, full: bool) -> Counter:
    stats: Counter = Counter()
    rows = conn.execute(
        """
        SELECT a.article_id, a.url, p.page_id, p.html, p.http_status, p.error
        FROM core.article a
        JOIN LATERAL (
            SELECT page_id, html, http_status, error FROM raw.page p
            WHERE p.url = a.url ORDER BY fetched_at DESC LIMIT 1
        ) p ON true
        WHERE a.canonical_url IS NOT NULL AND (%s OR a.text_status = 'pending')
        """,
        (full,),
    ).fetchall()
    for article_id, url, page_id, html, http_status, error in rows:
        ex = extract_text(html, url, http_status, error)
        conn.execute(
            """
            UPDATE core.article SET text = %s, text_status = %s, page_published_at = %s, page_id = %s, updated_at = now()
            WHERE article_id = %s
            """,
            (ex.text, ex.status, ex.page_date, page_id, article_id),
        )
        stats[ex.status] += 1
    return stats


def feed_texts(conn: psycopg.Connection) -> Counter:
    """Artigo cujo texto veio na própria fonte (Steam): grava o texto sem baixar página (text_status = feed)."""
    cur = conn.execute(
        """
        UPDATE core.article a SET text = t.reported_text, text_status = 'feed', updated_at = now()
        FROM (
            SELECT DISTINCT ON (article_id) article_id, reported_text
            FROM core.article_sighting
            WHERE article_id IS NOT NULL AND reported_text IS NOT NULL
            ORDER BY article_id, fetched_at DESC
        ) t
        WHERE t.article_id = a.article_id AND a.text_status IN ('pending', 'feed')
          AND a.text IS DISTINCT FROM t.reported_text
        """
    )
    return Counter({"feed": cur.rowcount}) if cur.rowcount else Counter()


def transform(conn: psycopg.Connection, full: bool = False, commit: bool = True) -> dict[str, Counter | int]:
    """Roda os 6 passos e faz um commit só no fim (erro no meio: nada é gravado). `commit=False` nos testes."""
    result = {
        "sightings": load_sightings(conn, full),
        "resolutions": apply_resolutions(conn),
        "link": link_articles(conn),
        "aggregated": refresh_aggregates(conn),
        "feed_text": feed_texts(conn),
        "text": extract_pages(conn, full),
    }
    if commit:
        conn.commit()
    return result
