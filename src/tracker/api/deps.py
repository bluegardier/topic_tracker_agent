"""Dependências das rotas: chave de acesso e conexões por papel (uma por requisição).

A conexão faz commit no fim da requisição e rollback se a rota levantar erro (o `with` do psycopg). Nos testes, as
duas conexões são trocadas por uma só, numa transação desfeita no fim (`app.dependency_overrides`).
"""

import hmac
from collections.abc import Iterator

import psycopg
from fastapi import Header, HTTPException, Request


def require_key(request: Request, x_api_key: str | None = Header(default=None)) -> None:
    expected = request.app.state.api_key
    if not x_api_key or not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="chave de acesso ausente ou errada (cabeçalho X-API-Key)")


def rw_conn(request: Request) -> Iterator[psycopg.Connection]:
    """agent_rw: lê core e agent, grava em agent (entregas, feedback, tarefas)."""
    with psycopg.connect(request.app.state.settings.conninfo("agent_rw")) as conn:
        yield conn


def ingest_conn(request: Request) -> Iterator[psycopg.Connection]:
    """ingestor_rw: escreve em core (parar ou apagar um tópico)."""
    with psycopg.connect(request.app.state.settings.conninfo("ingestor_rw")) as conn:
        yield conn
