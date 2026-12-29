"""Worker da fila (`agent.job`): toma uma tarefa, roda o pipeline do tipo dela e grava o resultado.

Dois donos:
- a API roda `worker_loop` (só `bootstrap_topic`, o tópico recém-criado), para sempre;
- o agendador das 7h (`tracker.scheduler`) roda `drain` (só `daily_topic`), até a fila esvaziar ou o prazo acabar.

Os dois tomam com `FOR UPDATE SKIP LOCKED`, então convivem. Erro na tarefa vira `jobs.fail`: nova tentativa com
espera crescente, ou caixa de falhas (`dead`). `PermanentError` (ex.: chave do Gemini inválida) não tenta de novo.
"""

import asyncio
import json
import logging
import time
from collections.abc import Callable
from datetime import date, datetime, timezone
from typing import Any

import psycopg

from core.db.settings import DbSettings
from tracker import jobs

log = logging.getLogger(__name__)
POLL_SECONDS = 2.0

# runner(params, on_step=..., metadata=...) -> dict. Um por tipo de tarefa.
Runner = Callable[..., dict]


def default_runners(bootstrap: Callable[..., dict] | None = None) -> dict[str, Runner]:
    from tracker.pipeline import bootstrap_topic, daily_topic

    boot = bootstrap or bootstrap_topic
    return {
        "bootstrap_topic": lambda p, **kw: boot(p["slug"], days=p.get("days", 14), **kw),
        "daily_topic": lambda p, **kw: daily_topic(p["slug"], run_date=date.fromisoformat(p["run_date"]), **kw),
    }


def _plain(info: dict) -> dict:
    return json.loads(json.dumps(info, default=str))  # Counter, date etc. viram JSON simples


def _connect(settings: DbSettings):
    return psycopg.connect(settings.conninfo("agent_rw"), autocommit=True)  # cada etapa aparece na hora


def _retry(exc: BaseException) -> bool:
    from tracker.node_errors import classify

    return classify(exc) != "permanent"


def run_one(settings: DbSettings, runners: dict[str, Runner], connect=_connect,
            kinds: list[str] | None = None) -> jobs.Job | None:
    """Toma e roda a próxima tarefa (dos `kinds` dados). Devolve a tarefa depois de rodada, ou None se não há."""
    with connect(settings) as conn:
        job = jobs.claim_next(conn, kinds)
        if job is None:
            return None
        log.info("tarefa %s (%s, tentativa %d) começou: %s", job.job_id, job.kind, job.attempts, job.params)
        try:
            runners[job.kind](job.params,
                              on_step=lambda step, info: jobs.set_step(conn, job.job_id, step, _plain(info)),
                              metadata={"job_id": job.job_id, "topic": job.params.get("slug")})
            jobs.finish(conn, job.job_id)
            log.info("tarefa %s pronta", job.job_id)
        except Exception as e:  # a tarefa falha, o worker não: a mensagem fica na tarefa
            status = jobs.fail(conn, job.job_id, f"{type(e).__name__}: {e}", retry=_retry(e))
            log.exception("tarefa %s falhou (agora: %s)", job.job_id, status)
        return jobs.get(conn, job.job_id)


def requeue(settings: DbSettings, kinds: list[str] | None = None, connect=_connect) -> int:
    with connect(settings) as conn:
        return jobs.requeue_stale(conn, kinds)


def drain(settings: DbSettings, runners: dict[str, Runner], kinds: list[str], deadline: float,
          connect=_connect, sleep=time.sleep, clock=time.monotonic) -> list[jobs.Job]:
    """Roda as tarefas até não sobrar nenhuma (incluindo as que esperam nova tentativa) ou até `deadline`
    (`clock()`, em segundos). Devolve as tarefas rodadas, na ordem."""
    ran: list[jobs.Job] = []
    while clock() < deadline:
        job = run_one(settings, runners, connect, kinds)
        if job is not None:
            ran.append(job)
            continue
        with connect(settings) as conn:
            left, next_at = jobs.pending(conn, kinds)
        if not left:
            break
        wait = (next_at - datetime.now(timezone.utc)).total_seconds() if next_at else POLL_SECONDS
        sleep(max(1.0, min(wait, deadline - clock(), 300.0)))
    return ran


async def worker_loop(settings: DbSettings, runners: dict[str, Runner], kinds: list[str],
                      poll: float = POLL_SECONDS) -> None:
    n = await asyncio.to_thread(requeue, settings, kinds)
    if n:
        log.warning("%d tarefa(s) órfã(s) voltaram para a fila", n)
    while True:
        try:
            ran = await asyncio.to_thread(run_one, settings, runners, _connect, kinds)
        except Exception:  # banco fora do ar, por exemplo: espera e tenta de novo
            log.exception("worker: erro ao tomar tarefa")
            ran = None
        if ran is None:
            await asyncio.sleep(poll)


def summary(job: jobs.Job) -> dict[str, Any]:
    return {"job_id": job.job_id, "slug": job.params.get("slug"), "status": job.status, "error": job.error}
