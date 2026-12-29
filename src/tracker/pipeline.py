"""Do tópico recém-criado até a primeira linha do tempo (T3). Usado pela CLI (`run`) e pelo worker da API.

`ingest_topic`: coleta, transform, resolve, pages, transform, embeddings e histórias (o `run` da CLI do T0/T1).
`bootstrap_topic`: `ingest_topic` dos últimos N dias e depois o grafo do dia de hoje, gravando.

Exemplo: a página aprova a ficha de "silksong" e enfileira `bootstrap_topic`; o worker roda, avisando cada etapa em
`on_step("coleta", {...})`, e no fim a linha do tempo já tem as notícias de hoje.

`daily_topic` (T4, agendador das 7h): coleta os dias pendentes (até `MAX_CATCHUP_DAYS` para trás) e roda o grafo de
cada dia fechado, em ordem. Idempotente: dia com `agent.day_run` é pulado, então uma nova tentativa da tarefa só faz
o que faltou.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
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
    out: dict[str, Any] = {"segundos": {}}
    mark = time.perf_counter()

    def step(name: str, info: Any) -> None:
        nonlocal mark
        out[name] = dict(info) if hasattr(info, "items") else info
        conn.commit()
        now = time.perf_counter()
        out["segundos"][name] = round(now - mark, 1)  # quanto a etapa levou (ex.: páginas por minuto no T4)
        mark = now
        log.info("%s (%.0f s): %s", name, out["segundos"][name], out[name])
        on_step(name, {name: out[name], "segundos": out["segundos"]})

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


def run_day(slug: str, day: date, settings: DbSettings, llms=None, config_extra: dict | None = None,
            checkpointer_factory=None) -> dict[str, Any]:
    """Grafo do dia, gravando. Devolve o resumo (histórias, entregues, ocultas, erros, retomado).

    Com checkpointer (T4), `thread_id = day:{slug}:{dia}`:
    - o último checkpoint tem passo pendente (`next`): a rodada anterior caiu no meio, então retoma com input `None`;
      as histórias que já terminaram não são refeitas;
    - senão começa do zero, apagando antes o checkpoint de uma rodada completa anterior. Sem isso, os reducers
      (`updates: operator.add`) somariam as entregas velhas às novas.
    """
    return asyncio.run(_run_day(slug, day, settings, llms, config_extra, checkpointer_factory))


async def _run_day(slug, day, settings, llms, config_extra, checkpointer_factory) -> dict[str, Any]:
    from tracker.checkpointer import async_postgres_checkpointer
    from tracker.graph import build_day_graph, new_day_state
    from tracker.topic_spec import load_spec

    factory = checkpointer_factory or (lambda: async_postgres_checkpointer(settings))
    thread_id = f"day:{slug}:{day.isoformat()}"
    with psycopg.connect(settings.conninfo("agent_ro")) as ro, psycopg.connect(settings.conninfo("agent_rw")) as rw:
        spec = load_spec(ro, slug)
        async with factory() as saver:
            graph = build_day_graph(llms, checkpointer=saver)
            config = {"configurable": {"conn_ro": ro, "conn_rw": rw, "save": True, "thread_id": thread_id},
                      "run_name": f"dia {slug} {day}", **(config_extra or {})}
            resumed = bool((await graph.aget_state(config)).next)
            if resumed:
                log.warning("%s %s: retomando a rodada interrompida", slug, day)
            else:
                await saver.adelete_thread(thread_id)
            state = await graph.ainvoke(None if resumed else new_day_state(spec, day), config)
    return {"historias": len(state["stories"]), "entregues": len(state["updates"]),
            "ocultas": len(state["hidden"]), "erros": len(state["errors"]), "retomado": resumed}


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


MAX_CATCHUP_DAYS = 7


def pending_days(conn: psycopg.Connection, topic_id: int, run_date: date, max_days: int = MAX_CATCHUP_DAYS) -> list[date]:
    """Dias fechados (até ontem, em UTC) que ainda não rodaram, do mais antigo ao mais novo, no máximo `max_days`.

    Começa no dia seguinte ao último `day_run` (ou à última entrega, para tópicos de antes do T4). Ex.: rodada de
    30/12, último dia rodado 26/12: [27/12, 28/12, 29/12]. Máquina desligada por 10 dias: só os 7 últimos.
    """
    last = conn.execute(
        """SELECT greatest((SELECT max(day) FROM agent.day_run WHERE topic_id = %(t)s),
                           (SELECT max(day) FROM agent.delivery WHERE topic_id = %(t)s))""", {"t": topic_id}).fetchone()[0]
    yesterday = run_date - timedelta(days=1)
    start = max(yesterday - timedelta(days=max_days - 1), last + timedelta(days=1) if last else date.min)
    done = {r[0] for r in conn.execute("SELECT day FROM agent.day_run WHERE topic_id = %s AND day >= %s",
                                       (topic_id, start))}
    return [start + timedelta(days=i) for i in range((yesterday - start).days + 1) if start + timedelta(days=i) not in done]


def daily_topic(slug: str, run_date: date | None = None, max_days: int = MAX_CATCHUP_DAYS, on_step: OnStep = _noop,
                settings: DbSettings | None = None, ingest: Callable[..., dict] = ingest_topic,
                day_runner: Callable[..., dict] = run_day, metadata: dict | None = None) -> dict[str, Any]:
    """A rodada diária de um tópico: coleta os dias pendentes e roda o grafo de cada um, gravando.

    O dia é UTC e fechado: às 7h de Brasília (10h UTC) o "ontem" já terminou, e a coleta dele fica completa.
    """
    settings = settings or DbSettings()
    run_date = run_date or datetime.now(timezone.utc).date()
    with psycopg.connect(settings.conninfo("ingestor_rw")) as conn:
        topic = get_topic(conn, slug)
        with psycopg.connect(settings.conninfo("agent_rw")) as rw:
            days = pending_days(rw, topic.topic_id, run_date, max_days)
        on_step("dias", {"dias": [d.isoformat() for d in days]})
        if not days:
            return {"dias": []}
        out = ingest(conn, topic, days[0], days[-1], on_step=on_step)
    out["dias"] = {}
    for day in days:
        with psycopg.connect(settings.conninfo("agent_rw")) as rw:  # a tentativa anterior pode ter gravado o dia
            if rw.execute("SELECT 1 FROM agent.day_run WHERE topic_id = %s AND day = %s",
                          (topic.topic_id, day)).fetchone():
                continue
        started = time.perf_counter()
        result = day_runner(slug, day, settings, config_extra={"metadata": {**(metadata or {}), "day": day.isoformat()}})
        out["dias"][day.isoformat()] = result | {"segundos": round(time.perf_counter() - started, 1)}
        on_step(f"dia {day.isoformat()}", {"dias_rodados": out["dias"]})
    return out
