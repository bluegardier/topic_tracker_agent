"""Gravação do que foi entregue (T2, passo 8, parte da tabela): `agent.delivery` + `agent.delivered_fact`.

Rodar o mesmo dia de novo substitui a entrega daquela história (não duplica). Quem chama é o grafo, com uma conexão
`agent_rw`; a chamada é sua, a tabela é do Claude.

Exemplo: save_delivery(rw, "divinity", date(2026, 12, 14), update, articles, prompt_version="4686cb67fc09")
grava a notícia da PAX East e os 3 fatos; amanhã `topic_timeline` devolve esses fatos.
"""

from collections import Counter
from datetime import date

import psycopg
from psycopg.types.json import Jsonb

from tracker.grounding import resolve_source
from tracker.schemas import StoryUpdate


def save_delivery(conn_rw: psycopg.Connection, topic_slug: str, day: date, update: StoryUpdate,
                  articles: list[dict], prompt_version: str | None = None) -> int:
    """Grava ou substitui a entrega; devolve o delivery_id. `articles`: os do `story_input` (para achar o artigo
    de cada fato pelo número que o LLM citou)."""
    (topic_id,) = conn_rw.execute("SELECT topic_id FROM core.topic WHERE slug = %s", (topic_slug,)).fetchone()
    ids = {a["key"]: a.get("article_id") for a in articles}
    sources = [ids[k] for k in update.sources if ids.get(k) is not None]
    (delivery_id,) = conn_rw.execute(
        """
        INSERT INTO agent.delivery (topic_id, story_id, day, headline, summary, category, novelty, importance,
                                    confidence, prompt_version, verified, source_article_ids)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (topic_id, story_id, day) DO UPDATE SET
            headline = EXCLUDED.headline, summary = EXCLUDED.summary, category = EXCLUDED.category,
            novelty = EXCLUDED.novelty, importance = EXCLUDED.importance, confidence = EXCLUDED.confidence,
            prompt_version = EXCLUDED.prompt_version, verified = EXCLUDED.verified,
            source_article_ids = EXCLUDED.source_article_ids, created_at = now()
        RETURNING delivery_id
        """,
        (topic_id, update.story_id, day, update.headline, update.summary, update.category, update.novelty,
         update.importance, update.confidence, prompt_version, update.verified, sources),
    ).fetchone()
    conn_rw.execute("DELETE FROM agent.delivered_fact WHERE delivery_id = %s", (delivery_id,))
    for pos, f in enumerate(update.new_facts, start=1):
        art = resolve_source(f.source, articles)
        conn_rw.execute(
            "INSERT INTO agent.delivered_fact (delivery_id, position, text, quote, status, article_id) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (delivery_id, pos, f.text, f.quote, f.status, art.get("article_id") if art else None),
        )
    return delivery_id


def save_day_run(conn_rw: psycopg.Connection, topic_slug: str, day: date, stories: int, delivered: int,
                 hidden: list[str], errors: list[str], warnings: list[str]) -> None:
    """Resumo da rodada do dia (`agent.day_run`): o que a página mostra como "N ocultas (motivos)"."""
    (topic_id,) = conn_rw.execute("SELECT topic_id FROM core.topic WHERE slug = %s", (topic_slug,)).fetchone()
    conn_rw.execute(
        """
        INSERT INTO agent.day_run (topic_id, day, stories, delivered, hidden, errors, warnings)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (topic_id, day) DO UPDATE SET
            stories = EXCLUDED.stories, delivered = EXCLUDED.delivered, hidden = EXCLUDED.hidden,
            errors = EXCLUDED.errors, warnings = EXCLUDED.warnings, finished_at = now()
        """,
        (topic_id, day, stories, delivered, Jsonb(dict(Counter(hidden))), errors, warnings),
    )


def save_run_errors(conn_rw: psycopg.Connection, topic_slug: str, day: date, failures: list[dict]) -> None:
    """Falhas técnicas das histórias do dia (`agent.run_error`). Rodar o dia de novo substitui as do dia."""
    (topic_id,) = conn_rw.execute("SELECT topic_id FROM core.topic WHERE slug = %s", (topic_slug,)).fetchone()
    conn_rw.execute("DELETE FROM agent.run_error WHERE topic_id = %s AND day = %s", (topic_id, day))
    for f in failures:
        conn_rw.execute(
            "INSERT INTO agent.run_error (topic_id, day, story_id, node, kind, message) VALUES (%s, %s, %s, %s, %s, %s)",
            (topic_id, day, f.get("story_id"), f.get("node"), f["kind"], f["message"]),
        )
