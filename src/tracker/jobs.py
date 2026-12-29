"""Fila de tarefas em segundo plano, no próprio Postgres (`agent.job`, T3). Conexão: agent_rw.

Analogia: a comanda da cozinha. O garçom (a API) pendura a comanda e responde na hora ("pedido 12 anotado"); o
cozinheiro (o worker) pega a próxima comanda livre, marca "fazendo", e no fim "pronto" ou "deu problema".

`claim_next` usa `FOR UPDATE SKIP LOCKED`: dois workers nunca pegam a mesma tarefa, e nenhum espera o outro.
Uma tarefa "running" que ficou órfã (a API caiu no meio) volta para "queued" com `requeue_stale` quando a API sobe.
A fila de verdade (Redis/RabbitMQ, retry e DLQ) fica para o T4.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

MAX_ATTEMPTS = 3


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


COLUMNS = ("job_id, kind, topic_id, params, status, step, progress, error, attempts, created_at, started_at, "
           "finished_at")


def _job(row) -> Job | None:
    return Job(*row) if row else None


def enqueue(conn: psycopg.Connection, kind: str, topic_id: int | None = None, params: dict | None = None) -> Job:
    row = conn.execute(f"INSERT INTO agent.job (kind, topic_id, params) VALUES (%s, %s, %s) RETURNING {COLUMNS}",
                       (kind, topic_id, Jsonb(params or {}))).fetchone()
    return _job(row)


def claim_next(conn: psycopg.Connection) -> Job | None:
    """Toma a tarefa mais antiga na fila e marca como "running". `None` se a fila está vazia."""
    row = conn.execute(
        f"""
        UPDATE agent.job SET status = 'running', started_at = now(), attempts = attempts + 1, error = NULL
        WHERE job_id = (SELECT job_id FROM agent.job WHERE status = 'queued'
                        ORDER BY created_at, job_id LIMIT 1 FOR UPDATE SKIP LOCKED)
        RETURNING {COLUMNS}
        """
    ).fetchone()
    return _job(row)


def set_step(conn: psycopg.Connection, job_id: int, step: str, progress: dict[str, Any] | None = None) -> None:
    """Etapa atual (ex.: "coleta") e o que já se sabe dela; `progress` acumula as etapas anteriores."""
    conn.execute("UPDATE agent.job SET step = %s, progress = progress || %s WHERE job_id = %s",
                 (step, Jsonb(progress or {}), job_id))


def finish(conn: psycopg.Connection, job_id: int, progress: dict[str, Any] | None = None) -> None:
    conn.execute("UPDATE agent.job SET status = 'done', step = 'pronto', finished_at = now(), "
                 "progress = progress || %s WHERE job_id = %s", (Jsonb(progress or {}), job_id))


def fail(conn: psycopg.Connection, job_id: int, error: str) -> None:
    conn.execute("UPDATE agent.job SET status = 'failed', finished_at = now(), error = %s WHERE job_id = %s",
                 (error[:2000], job_id))


def requeue_stale(conn: psycopg.Connection) -> int:
    """Ao subir a API: tarefas "running" são órfãs (só existe um worker). Voltam para a fila, até MAX_ATTEMPTS;
    depois disso falham, para uma tarefa que derruba a API não entrar em laço."""
    conn.execute("UPDATE agent.job SET status = 'failed', finished_at = now(), error = 'interrompida demais' "
                 "WHERE status = 'running' AND attempts >= %s", (MAX_ATTEMPTS,))
    return conn.execute("UPDATE agent.job SET status = 'queued', step = NULL WHERE status = 'running'").rowcount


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
