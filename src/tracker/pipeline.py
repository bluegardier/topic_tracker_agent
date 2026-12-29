"""Do tópico recém-criado até a primeira linha do tempo (T3). Usado pela CLI (`run`) e pelo worker da API.

`ingest_topic`: coleta, transform, resolve, pages, transform, embeddings e histórias (o `run` da CLI do T0/T1).
`bootstrap_topic`: `ingest_topic` dos últimos N dias e depois o grafo do dia de hoje, gravando.

Exemplo: a página aprova a ficha de "silksong" e enfileira `bootstrap_topic`; o worker roda, avisando cada etapa em
`on_step("coleta", {...})`, e no fim a linha do tempo já tem as notícias de hoje.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import psycopg

from core.db.settings import DbSettings
from tracker.collect import DEFAULT_SOURCES, collect
from tracker.pages import fetch_pages
from tracker.resolve import resolve
from tracker.topics import Topic, get_topic
from tracker.transform import transform

log = logging.getLogger(__name__)

OnStep = Callable[[str, dict[str, Any]], None]


def _noop(step: str, info: dict[str, Any]) -> None:
    pass


def ingest_topic(conn: psycopg.Connection, topic: Topic, since: date, until: date, sources: list[str] | None = None,
                 force: bool = False, resolve_limit: int = 100, pages_limit: int = 500, embed: bool = True,
                 on_step: OnStep = _noop) -> dict[str, Any]:
    """Conexão ingestor_rw. Grava (commit) ao fim de cada etapa: uma falha no meio não perde o que já veio."""
    out: dict[str, Any] = {}

    def step(name: str, info: Any) -> None:
        out[name] = dict(info) if hasattr(info, "items") else info
        conn.commit()
        log.info("%s: %s", name, out[name])
        on_step(name, {name: out[name]})

    step("coleta", collect(conn, topic, since, until, sources or DEFAULT_SOURCES, force=force))
    step("transform", transform(conn))
    step("links", resolve(conn, resolve_limit, topic.topic_id))
    step("transform_links", transform(conn))
    step("paginas", fetch_pages(conn, pages_limit, topic.topic_id))
    step("transform_paginas", transform(conn))
    if embed:
        from core.http.ratelimit import MultiWindowRateLimiter
        from tracker import embed as embedding
        from tracker.stories.assign import assign_topic

        limiter = MultiWindowRateLimiter([(1, 1.0), (50, 60)])
        embedder = embedding.gemini_embedder()
        for kind in ("title", "title_text"):
            step(f"embeddings_{kind}", embedding.embed_articles(conn, embedder, kind=kind, topic_id=topic.topic_id,
                                                                limiter=limiter))
        step("historias", assign_topic(conn, topic.topic_id))
    return out


def run_day(slug: str, day: date, settings: DbSettings, llms=None, config_extra: dict | None = None) -> dict[str, Any]:
    """Grafo do dia, gravando. Devolve o resumo (histórias, entregues, ocultas, erros)."""
    from tracker.graph import build_day_graph, new_day_state
    from tracker.topic_spec import load_spec

    with psycopg.connect(settings.conninfo("agent_ro")) as ro, psycopg.connect(settings.conninfo("agent_rw")) as rw:
        spec = load_spec(ro, slug)
        config = {"configurable": {"conn_ro": ro, "conn_rw": rw, "save": True}, "run_name": f"dia {slug} {day}",
                  **(config_extra or {})}
        state = asyncio.run(build_day_graph(llms).ainvoke(new_day_state(spec, day), config))
    return {"historias": len(state["stories"]), "entregues": len(state["updates"]),
            "ocultas": len(state["hidden"]), "erros": len(state["errors"])}


def bootstrap_topic(slug: str, days: int = 14, on_step: OnStep = _noop, today: date | None = None,
                    settings: DbSettings | None = None, ingest: Callable[..., dict] = ingest_topic,
                    day_runner: Callable[..., dict] = run_day, metadata: dict | None = None) -> dict[str, Any]:
    """Coleta os últimos `days` dias e roda o grafo do dia de hoje. `ingest` e `day_runner` trocáveis nos testes."""
    settings = settings or DbSettings()
    today = today or date.today()
    with psycopg.connect(settings.conninfo("ingestor_rw")) as conn:
        topic = get_topic(conn, slug)
        out = ingest(conn, topic, today - timedelta(days=days), today, on_step=on_step)
    on_step("grafo_do_dia", {})
    out["grafo_do_dia"] = day_runner(slug, today, settings, config_extra={"metadata": metadata or {}})
    on_step("grafo_do_dia", {"grafo_do_dia": out["grafo_do_dia"]})
    return out
