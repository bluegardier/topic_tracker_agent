"""Feedback do usuário sobre uma notícia entregue (`agent.feedback`, T3). Conexão: agent_rw.

Exemplo: add_feedback(rw, 812, "repetida", note="já tinha chegado em 3/12") marca a entrega 812. O
`tracker.golden.feedback_export` transforma isso num caso candidato do gabarito da novidade.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import psycopg

FeedbackKind = Literal["util", "repetida", "irrelevante", "categoria_errada"]


@dataclass
class Feedback:
    feedback_id: int
    delivery_id: int
    kind: str
    category_suggested: str | None
    note: str | None
    created_at: datetime


def add_feedback(conn_rw: psycopg.Connection, delivery_id: int, kind: FeedbackKind,
                 category_suggested: str | None = None, note: str | None = None) -> Feedback:
    """Grava o feedback. `LookupError` se a entrega não existe; `ValueError` se `categoria_errada` vier sem a
    categoria certa (ou outra marcação vier com categoria)."""
    if (kind == "categoria_errada") != (category_suggested is not None):
        raise ValueError("categoria_errada pede category_suggested; os outros tipos não")
    if conn_rw.execute("SELECT 1 FROM agent.delivery WHERE delivery_id = %s", (delivery_id,)).fetchone() is None:
        raise LookupError(f"entrega não encontrada: {delivery_id}")
    row = conn_rw.execute(
        "INSERT INTO agent.feedback (delivery_id, kind, category_suggested, note) VALUES (%s, %s, %s, %s) "
        "RETURNING feedback_id, delivery_id, kind, category_suggested, note, created_at",
        (delivery_id, kind, category_suggested, note or None),
    ).fetchone()
    return Feedback(*row)


def list_feedback(conn_rw: psycopg.Connection, kinds: list[str] | None = None) -> list[Feedback]:
    rows = conn_rw.execute(
        "SELECT feedback_id, delivery_id, kind, category_suggested, note, created_at FROM agent.feedback "
        "WHERE %s::text[] IS NULL OR kind = ANY(%s::text[]) ORDER BY created_at, feedback_id",
        (kinds, kinds),
    ).fetchall()
    return [Feedback(*r) for r in rows]
