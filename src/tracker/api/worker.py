"""Worker da fila (`agent.job`): roda dentro da API, uma tarefa por vez, numa thread (o pipeline é síncrono).

Ao subir: tarefas "running" órfãs voltam para a fila (`jobs.requeue_stale`). Depois, a cada `POLL_SECONDS`, toma a
próxima. Cada etapa do pipeline vira `jobs.set_step` (a página mostra o progresso); erro vira `failed` com a
mensagem, e o worker segue para a próxima tarefa.
"""

import asyncio
import json
import logging
from collections.abc import Callable

import psycopg

from core.db.settings import DbSettings
from tracker import jobs

log = logging.getLogger(__name__)
POLL_SECONDS = 2.0


def _plain(info: dict) -> dict:
    return json.loads(json.dumps(info, default=str))  # Counter, date etc. viram JSON simples


def _connect(settings: DbSettings):
    return psycopg.connect(settings.conninfo("agent_rw"), autocommit=True)  # cada etapa aparece na hora


def run_one(settings: DbSettings, pipeline: Callable[..., dict], connect=_connect) -> jobs.Job | None:
    """Toma e roda a próxima tarefa. Devolve a tarefa rodada (ou None se a fila está vazia)."""
    with connect(settings) as conn:
        job = jobs.claim_next(conn)
        if job is None:
            return None
        log.info("tarefa %s (%s) começou: %s", job.job_id, job.kind, job.params)
        try:
            pipeline(job.params["slug"], days=job.params.get("days", 14),
                     on_step=lambda step, info: jobs.set_step(conn, job.job_id, step, _plain(info)),
                     metadata={"job_id": job.job_id, "topic": job.params["slug"]})
            jobs.finish(conn, job.job_id)
            log.info("tarefa %s pronta", job.job_id)
        except Exception as e:  # a tarefa falha, o worker não: a mensagem fica na tarefa para a página
            log.exception("tarefa %s falhou", job.job_id)
            jobs.fail(conn, job.job_id, f"{type(e).__name__}: {e}")
        return jobs.get(conn, job.job_id)


def requeue(settings: DbSettings) -> int:
    with psycopg.connect(settings.conninfo("agent_rw"), autocommit=True) as conn:
        return jobs.requeue_stale(conn)


async def worker_loop(settings: DbSettings, pipeline: Callable[..., dict], poll: float = POLL_SECONDS) -> None:
    n = await asyncio.to_thread(requeue, settings)
    if n:
        log.warning("%d tarefa(s) órfã(s) voltaram para a fila", n)
    while True:
        try:
            ran = await asyncio.to_thread(run_one, settings, pipeline)
        except Exception:  # banco fora do ar, por exemplo: espera e tenta de novo
            log.exception("worker: erro ao tomar tarefa")
            ran = None
        if ran is None:
            await asyncio.sleep(poll)
