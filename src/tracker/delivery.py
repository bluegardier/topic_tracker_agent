"""Gravação do que foi entregue (T2, passo 8, parte da tabela): `agent.delivery` + `agent.delivered_fact`.

Rodar o mesmo dia de novo substitui a entrega daquela história (não duplica). Quem chama é o grafo, com uma conexão
`agent_rw`; a chamada é sua, a tabela é do Claude.

Exemplo: save_delivery(rw, "divinity", date(2026, 12, 14), update, articles, prompt_version="4686cb67fc09")
grava a notícia da PAX East e os 3 fatos; amanhã `topic_timeline` devolve esses fatos.
"""

from datetime import date

import psycopg

from tracker.grounding import resolve_source
from tracker.schemas import StoryUpdate


def save_delivery(conn_rw: psycopg.Connection, topic_slug: str, day: date, update: StoryUpdate,
                  articles: list[dict], prompt_version: str | None = None) -> int:
    """Grava ou substitui a entrega; devolve o delivery_id. `articles`: os do `story_input` (para achar o artigo
    de cada fato pelo número que o LLM citou)."""
    (topic_id,) = conn_rw.execute("SELECT topic_id FROM core.topic WHERE slug = %s", (topic_slug,)).fetchone()
    (delivery_id,) = conn_rw.execute(
        """
        INSERT INTO agent.delivery (topic_id, story_id, day, headline, summary, category, novelty, importance,
                                    confidence, prompt_version)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (topic_id, story_id, day) DO UPDATE SET
            headline = EXCLUDED.headline, summary = EXCLUDED.summary, category = EXCLUDED.category,
            novelty = EXCLUDED.novelty, importance = EXCLUDED.importance, confidence = EXCLUDED.confidence,
            prompt_version = EXCLUDED.prompt_version, created_at = now()
        RETURNING delivery_id
        """,
        (topic_id, update.story_id, day, update.headline, update.summary, update.category, update.novelty,
         update.importance, update.confidence, prompt_version),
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
