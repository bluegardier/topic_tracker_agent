"""Ferramentas de leitura do T2: o que o workflow recebe do banco.

- `stories_of_day`: as histórias de um tópico que ganharam artigo num dia (UTC).
- `story_input`: o JSON de uma história num dia, no formato de `docs/roadmap/t2_entregavel.md`.
- `topic_timeline`: o que já foi entregue sobre o tópico antes do dia (de `agent.delivery`).

`story_input` e `topic_timeline` leem com papéis diferentes: artigos com `agent_ro` (só `core`), linha do tempo com
`agent_rw` (o `agent_ro` não enxerga o schema `agent`).

Exemplo (Divinity, PAX East):
    story_input(conn, 812, date(2026, 12, 14), timeline=topic_timeline(rw, "divinity", date(2026, 12, 14)))
    -> {"story_id": 812, "topic": "divinity", "day": "2026-12-14", "n_articles": 36, "articles": [...15],
        "timeline": [{"day": "2026-12-03", "text": "...", "status": "confirmado"}, ...]}
"""

from datetime import date

import psycopg

from tracker.golden.items import LANGUAGES, article_key
from tracker.stories.assign import DEFAULT_METHOD

# Quanto a novidade lê de cada artigo, e de quantos artigos. Uma história pode ter 34 artigos num dia: os 15
# primeiros (oficiais, depois os com texto, depois os mais antigos) bastam e o custo fica previsível.
TEXT_CHARS = 1500
MAX_ARTICLES = 15


def stories_of_day(conn: psycopg.Connection, topic_slug: str, day: date, method: str = DEFAULT_METHOD) -> list[int]:
    rows = conn.execute(
        """
        SELECT DISTINCT sa.story_id
        FROM core.story_article sa
        JOIN core.topic t ON t.topic_id = sa.topic_id
        JOIN core.article a USING (article_id)
        WHERE t.slug = %s AND sa.method = %s AND (a.published_at AT TIME ZONE 'UTC')::date = %s
          AND a.language = ANY(%s)
        ORDER BY 1
        """,
        (topic_slug, method, day, list(LANGUAGES)),
    ).fetchall()
    return [r[0] for r in rows]


def trim(text: str | None, chars: int) -> str | None:
    if not text:
        return None
    text = text.strip()
    return text if len(text) <= chars else text[:chars].rstrip() + "..."


def story_input(conn: psycopg.Connection, story_id: int, day: date, timeline: list[dict] | None = None,
                text_chars: int = TEXT_CHARS, max_articles: int = MAX_ARTICLES) -> dict:
    """Artigos da história publicados no dia. `n` numera os artigos como o LLM os vê (é o que ele cita)."""
    head = conn.execute(
        "SELECT t.slug FROM core.story s JOIN core.topic t USING (topic_id) WHERE s.story_id = %s", (story_id,)
    ).fetchone()
    if head is None:
        raise LookupError(f"história {story_id} não existe")
    rows = conn.execute(
        """
        SELECT a.article_id, a.gn_id, a.canonical_url, a.source_name, a.language, a.published_at, a.official,
               a.title, a.text
        FROM core.story_article sa JOIN core.article a USING (article_id)
        WHERE sa.story_id = %s AND (a.published_at AT TIME ZONE 'UTC')::date = %s AND a.language = ANY(%s)
        ORDER BY a.official DESC, (a.text IS NULL), a.published_at, a.article_id
        """,
        (story_id, day, list(LANGUAGES)),
    ).fetchall()
    articles = [
        {"n": i, "key": article_key(gn, url), "article_id": aid, "source": src, "language": lang,
         "published_at": pub.isoformat(), "official": official, "title": title, "text": trim(text, text_chars)}
        for i, (aid, gn, url, src, lang, pub, official, title, text) in enumerate(rows[:max_articles], start=1)
    ]
    return {"story_id": story_id, "topic": head[0], "day": day.isoformat(), "n_articles": len(rows),
            "articles": articles, "timeline": timeline or []}


def topic_timeline(conn_rw: psycopg.Connection, topic_slug: str, before: date) -> list[dict]:
    """Fatos entregues antes do dia, em ordem. É o "arquivo do jornal" que a novidade consulta."""
    rows = conn_rw.execute(
        """
        SELECT d.day, f.text, f.status
        FROM agent.delivered_fact f
        JOIN agent.delivery d USING (delivery_id)
        JOIN core.topic t ON t.topic_id = d.topic_id
        WHERE t.slug = %s AND d.day < %s
        ORDER BY d.day, d.delivery_id, f.position
        """,
        (topic_slug, before),
    ).fetchall()
    return [{"day": d.isoformat(), "text": text, "status": status} for d, text, status in rows]
