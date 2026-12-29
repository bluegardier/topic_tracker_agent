"""Fila de tarefas em segundo plano, no próprio Postgres (`agent.job`, T3). Conexão: agent_rw.

Analogia: a comanda da cozinha. O garçom (a API) pendura a comanda e responde na hora ("pedido 12 anotado"); o
cozinheiro (o worker) pega a próxima comanda livre, marca "fazendo", e no fim "pronto" ou "deu problema".

`claim_next` usa `FOR UPDATE SKIP LOCKED`: dois workers nunca pegam a mesma tarefa, e nenhum espera o outro.
Uma tarefa "running" que ficou órfã (a API caiu no meio) volta para "queued" com `requeue_stale` quando a API sobe.

T4: "pelo menos uma vez". Tarefa que falha volta para a fila com espera crescente (`not_before`: 1, 5, 25 min) e, na
`MAX_ATTEMPTS`-ésima falha, vai para a caixa de falhas (`dead`). Como uma tarefa pode rodar mais de uma vez, ela
precisa ser idempotente (ex.: `daily_topic` pula o dia que já tem `day_run`). `enqueue_once` usa a chave única
`(topic_id, run_date)` da tarefa diária.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

MAX_ATTEMPTS = 3
BACKOFF_MINUTES = 1  # espera antes da tentativa n+1: BACKOFF_MINUTES × 5^(n-1)


@dataclass
class Job:
    job_id: int
    kind: str
    topic_id: int | None
    params: dict
    status: str
    step: str | None
    progress: dict
    error: str | None
    attempts: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    not_before: datetime | None = None


COLUMNS = ("job_id, kind, topic_id, params, status, step, progress, error, attempts, created_at, started_at, "
           "finished_at, not_before")


def _job(row) -> Job | None:
    return Job(*row) if row else None


def enqueue(conn: psycopg.Connection, kind: str, topic_id: int | None = None, params: dict | None = None) -> Job:
    row = conn.execute(f"INSERT INTO agent.job (kind, topic_id, params) VALUES (%s, %s, %s) RETURNING {COLUMNS}",
                       (kind, topic_id, Jsonb(params or {}))).fetchone()
    return _job(row)


def enqueue_once(conn: psycopg.Connection, kind: str, topic_id: int, params: dict) -> Job | None:
    """Enfileira só se ainda não existe a tarefa com a mesma chave (índice `job_daily_once`). `None` se já existia."""
    row = conn.execute(f"""INSERT INTO agent.job (kind, topic_id, params) VALUES (%s, %s, %s)
                           ON CONFLICT (topic_id, (params ->> 'run_date')) WHERE kind = 'daily_topic' DO NOTHING
                           RETURNING {COLUMNS}""", (kind, topic_id, Jsonb(params))).fetchone()
    return _job(row)


def claim_next(conn: psycopg.Connection, kinds: list[str] | None = None) -> Job | None:
    """Toma a tarefa mais antiga na fila (dos `kinds` dados) e marca como "running". `None` se não há."""
    row = conn.execute(
        f"""
        UPDATE agent.job SET status = 'running', started_at = now(), attempts = attempts + 1, error = NULL
        WHERE job_id = (SELECT job_id FROM agent.job
                        WHERE status = 'queued' AND (not_before IS NULL OR not_before <= now())
                          AND (%(k)s::text[] IS NULL OR kind = ANY(%(k)s))
                        ORDER BY created_at, job_id LIMIT 1 FOR UPDATE SKIP LOCKED)
        RETURNING {COLUMNS}
        """, {"k": kinds}
    ).fetchone()
    return _job(row)


def set_step(conn: psycopg.Connection, job_id: int, step: str, progress: dict[str, Any] | None = None) -> None:
    """Etapa atual (ex.: "coleta") e o que já se sabe dela; `progress` acumula as etapas anteriores."""
    conn.execute("UPDATE agent.job SET step = %s, progress = progress || %s WHERE job_id = %s",
                 (step, Jsonb(progress or {}), job_id))


def finish(conn: psycopg.Connection, job_id: int, progress: dict[str, Any] | None = None) -> None:
    conn.execute("UPDATE agent.job SET status = 'done', step = 'pronto', finished_at = now(), "
                 "progress = progress || %s WHERE job_id = %s", (Jsonb(progress or {}), job_id))


def fail(conn: psycopg.Connection, job_id: int, error: str, retry: bool = True) -> str:
    """Falhou: volta para a fila com espera crescente, ou vai para a caixa de falhas (`dead`) na última tentativa.
    `retry=False` (erro que não melhora tentando de novo): `failed` direto. Devolve o status novo."""
    row = conn.execute(
        """
        UPDATE agent.job SET error = %(error)s,
            status = CASE WHEN NOT %(retry)s THEN 'failed' WHEN attempts >= %(max)s THEN 'dead' ELSE 'queued' END,
            finished_at = CASE WHEN %(retry)s AND attempts < %(max)s THEN NULL ELSE now() END,
            not_before = CASE WHEN %(retry)s AND attempts < %(max)s
                              THEN now() + make_interval(mins => %(base)s * power(5, attempts - 1)::int) END
        WHERE job_id = %(id)s RETURNING status
        """,
        {"error": error[:2000], "retry": retry, "max": MAX_ATTEMPTS, "base": BACKOFF_MINUTES, "id": job_id},
    ).fetchone()
    return row[0] if row else "missing"


def pending(conn: psycopg.Connection, kinds: list[str] | None = None) -> tuple[int, datetime | None]:
    """Quantas tarefas ainda vão rodar (queued ou running) e quando a próxima em espera fica liberada."""
    return conn.execute(
        """SELECT count(*), min(not_before) FILTER (WHERE status = 'queued' AND not_before > now())
           FROM agent.job WHERE status IN ('queued', 'running') AND (%(k)s::text[] IS NULL OR kind = ANY(%(k)s))""",
        {"k": kinds}).fetchone()


def requeue_stale(conn: psycopg.Connection, kinds: list[str] | None = None) -> int:
    """Ao subir o dono da fila (a API para `bootstrap_topic`, o agendador para `daily_topic`): tarefas "running"
    dos `kinds` dele são órfãs (cada tipo tem um worker só). Voltam para a fila, até MAX_ATTEMPTS; depois vão para a
    caixa de falhas, para uma tarefa que derruba o processo não entrar em laço."""
    params = {"k": kinds, "max": MAX_ATTEMPTS}
    mine = "status = 'running' AND (%(k)s::text[] IS NULL OR kind = ANY(%(k)s))"
    conn.execute(f"UPDATE agent.job SET status = 'dead', finished_at = now(), error = 'interrompida demais' "
                 f"WHERE {mine} AND attempts >= %(max)s", params)
    return conn.execute(f"UPDATE agent.job SET status = 'queued', step = NULL WHERE {mine}", params).rowcount


def get(conn: psycopg.Connection, job_id: int) -> Job | None:
    return _job(conn.execute(f"SELECT {COLUMNS} FROM agent.job WHERE job_id = %s", (job_id,)).fetchone())


def list_recent(conn: psycopg.Connection, limit: int = 20) -> list[Job]:
    rows = conn.execute(f"SELECT {COLUMNS} FROM agent.job ORDER BY created_at DESC, job_id DESC LIMIT %s",
                        (limit,)).fetchall()
    return [Job(*r) for r in rows]


def find_by_param(conn: psycopg.Connection, key: str, value: str) -> Job | None:
    """A tarefa mais recente com `params[key] = value` (ex.: a do conversation_id que criou o tópico)."""
    row = conn.execute(f"SELECT {COLUMNS} FROM agent.job WHERE params ->> %s = %s ORDER BY job_id DESC LIMIT 1",
                       (key, value)).fetchone()
    return _job(row)
