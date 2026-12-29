"""Leituras da página (T3): a linha do tempo de um tópico e o resumo de um dia. Conexão: agent_rw (lê core e agent).

Cada entrega vem com os fatos (texto, trecho, status, artigo), as fontes (nome, manchete, link) e o feedback já
dado. As fontes saem de `source_article_ids` e, nas entregas antigas (antes da 0012), dos artigos dos fatos.
"""

from datetime import date

import psycopg

DELIVERY_SQL = """
    SELECT d.delivery_id, t.slug, t.name, d.day, d.story_id, d.headline, d.summary, d.category, d.novelty,
           d.importance, d.confidence, d.verified, d.source_article_ids, d.created_at
    FROM agent.delivery d JOIN core.topic t USING (topic_id)
"""
ORDER = {"alta": 0, "media": 1, "baixa": 2}


def _deliveries(conn: psycopg.Connection, where: str, params: tuple) -> list[dict]:
    rows = conn.execute(DELIVERY_SQL + where + " ORDER BY d.day DESC, d.delivery_id", params).fetchall()
    keys = ("delivery_id", "topic", "topic_name", "day", "story_id", "headline", "summary", "category", "novelty",
            "importance", "confidence", "verified", "source_article_ids", "created_at")
    items = [dict(zip(keys, r)) for r in rows]
    if not items:
        return []
    ids = [i["delivery_id"] for i in items]
    facts: dict[int, list[dict]] = {}
    for delivery_id, text, quote, status, article_id in conn.execute(
            "SELECT delivery_id, text, quote, status, article_id FROM agent.delivered_fact "
            "WHERE delivery_id = ANY(%s) ORDER BY delivery_id, position", (ids,)):
        facts.setdefault(delivery_id, []).append({"text": text, "quote": quote, "status": status,
                                                  "article_id": article_id})
    feedback: dict[int, list[dict]] = {}
    for delivery_id, kind, category, note, created_at in conn.execute(
            "SELECT delivery_id, kind, category_suggested, note, created_at FROM agent.feedback "
            "WHERE delivery_id = ANY(%s) ORDER BY created_at", (ids,)):
        feedback.setdefault(delivery_id, []).append({"kind": kind, "category_suggested": category, "note": note,
                                                     "created_at": created_at})
    article_ids = {a for i in items for a in i["source_article_ids"]}
    article_ids |= {f["article_id"] for fs in facts.values() for f in fs if f["article_id"]}
    articles = {r[0]: {"article_id": r[0], "source": r[1], "title": r[2], "url": r[3], "language": r[4]}
                for r in conn.execute(
                    "SELECT article_id, coalesce(source_name, domain), title, coalesce(canonical_url, url), language "
                    "FROM core.article WHERE article_id = ANY(%s)", (list(article_ids),))}
    for i in items:
        i["facts"] = facts.get(i["delivery_id"], [])
        order = list(dict.fromkeys(i["source_article_ids"] + [f["article_id"] for f in i["facts"] if f["article_id"]]))
        i["sources"] = [articles[a] for a in order if a in articles]
        i["feedback"] = feedback.get(i["delivery_id"], [])
        del i["source_article_ids"]
    return items


def topic_timeline_view(conn: psycopg.Connection, slug: str, since: date | None = None,
                        until: date | None = None) -> list[dict]:
    """Entregas do tópico, do dia mais novo para o mais antigo. `LookupError` se o tópico não existe."""
    if conn.execute("SELECT 1 FROM core.topic WHERE slug = %s", (slug,)).fetchone() is None:
        raise LookupError(f"tópico não encontrado: {slug}")
    return _deliveries(conn, "WHERE t.slug = %s AND (%s::date IS NULL OR d.day >= %s) "
                             "AND (%s::date IS NULL OR d.day <= %s)", (slug, since, since, until, until))


def day_digest(conn: psycopg.Connection, day: date) -> list[dict]:
    """Um bloco por tópico ativo: as entregas do dia (da mais importante para a menos) e a rodada (`day_run`)."""
    topics = conn.execute("SELECT topic_id, slug, name FROM core.topic WHERE active ORDER BY slug").fetchall()
    runs = {r[0]: {"stories": r[1], "delivered": r[2], "hidden": r[3], "errors": r[4], "warnings": r[5]}
            for r in conn.execute("SELECT topic_id, stories, delivered, hidden, errors, warnings FROM agent.day_run "
                                  "WHERE day = %s", (day,))}
    by_topic: dict[str, list[dict]] = {}
    for d in _deliveries(conn, "WHERE d.day = %s AND t.active", (day,)):
        by_topic.setdefault(d["topic"], []).append(d)
    return [{"topic": slug, "topic_name": name, "run": runs.get(topic_id),
             "deliveries": sorted(by_topic.get(slug, []), key=lambda d: ORDER[d["importance"]])}
            for topic_id, slug, name in topics]


def list_topics_view(conn: psycopg.Connection) -> list[dict]:
    """Tópicos para a página: ficha, buscas, se está ativo, quantas entregas e a data da última."""
    rows = conn.execute(
        """
        SELECT t.slug, t.name, t.active, t.entities, t.exclusions, t.interests, t.spec_approved_at IS NOT NULL,
               coalesce((SELECT json_agg(json_build_object('edition', q.edition, 'term', q.term)
                                         ORDER BY q.edition, q.term)
                         FROM core.topic_query q WHERE q.topic_id = t.topic_id), '[]'::json),
               (SELECT count(*) FROM agent.delivery d WHERE d.topic_id = t.topic_id),
               (SELECT max(d.day) FROM agent.delivery d WHERE d.topic_id = t.topic_id)
        FROM core.topic t ORDER BY t.slug
        """
    ).fetchall()
    keys = ("slug", "name", "active", "entities", "exclusions", "interests", "spec_approved", "queries",
            "deliveries", "last_delivery_day")
    return [dict(zip(keys, r)) for r in rows]
