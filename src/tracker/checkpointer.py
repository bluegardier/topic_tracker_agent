"""Checkpointer Postgres do LangGraph (schema `agent_graph`, papel agent_rw). `setup()` cria as tabelas na primeira
vez (idempotente).

- Conversa de criação de tópico (API, síncrono): a conversa pausada no `interrupt` sobrevive a reiniciar a API.
- Grafo do dia (T4, assíncrono): uma queda no meio do dia retoma de onde parou, sem refazer histórias prontas.
"""

import inspect
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool, ConnectionPool
from pydantic import BaseModel

from core.db.settings import DbSettings
from tracker import schemas

# Tipos próprios guardados no estado: liberados explicitamente para o serializador (ele avisa, e vai bloquear, tipos
# não registrados). Todos os modelos Pydantic de tracker.schemas (TopicSpec, StoryUpdate, NewFact...).
ALLOWED = [("tracker.schemas", name) for name, obj in vars(schemas).items()
           if inspect.isclass(obj) and issubclass(obj, BaseModel) and obj.__module__ == schemas.__name__]
POOL_KWARGS = {"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0,
               "options": "-c search_path=agent_graph"}


def serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=ALLOWED)


def postgres_checkpointer(settings: DbSettings) -> tuple[PostgresSaver, ConnectionPool]:
    pool = ConnectionPool(settings.conninfo("agent_rw"), min_size=1, max_size=4, open=True, kwargs=POOL_KWARGS)
    saver = PostgresSaver(pool, serde=serializer())
    saver.setup()
    return saver, pool


@asynccontextmanager
async def async_postgres_checkpointer(settings: DbSettings):
    async with AsyncConnectionPool(settings.conninfo("agent_rw"), min_size=1, max_size=4, open=False,
                                   kwargs=POOL_KWARGS) as pool:
        saver = AsyncPostgresSaver(pool, serde=serializer())
        await saver.setup()
        yield saver
