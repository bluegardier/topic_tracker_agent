"""Checkpointer Postgres das conversas (schema `agent_graph`, papel agent_rw): a conversa pausada no `interrupt`
sobrevive a reiniciar a API. `setup()` cria as tabelas na primeira vez (idempotente)."""

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from core.db.settings import DbSettings

# Tipos próprios guardados no estado da conversa: liberados explicitamente para o serializador (o padrão vai
# bloquear tipos não registrados).
ALLOWED = [("tracker.schemas", "TopicSpec"), ("tracker.schemas", "SearchQuery")]


def postgres_checkpointer(settings: DbSettings) -> tuple[PostgresSaver, ConnectionPool]:
    pool = ConnectionPool(settings.conninfo("agent_rw"), min_size=1, max_size=4, open=True,
                          kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0,
                                  "options": "-c search_path=agent_graph"})
    saver = PostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=ALLOWED))
    saver.setup()
    return saver, pool
