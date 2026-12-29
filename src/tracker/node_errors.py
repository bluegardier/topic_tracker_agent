"""Tratamento de erros dos nós de LLM (T2, item 10). Plano e decisões em `docs/agente/erros_grafo.md`.

Quatro tipos de erro, cada um com uma reação:
- passageiro (429, 5xx, timeout, conexão): `RetryPolicy` do LangGraph tenta de novo com espera crescente;
- resposta malformada (fora do formato): `ask_structured` tenta uma vez de novo mostrando o erro ao LLM; se falhar,
  levanta `MalformedOutput` e o nó segue o seu caminho seguro (nunca esconde a notícia em silêncio);
- permanente (chave inválida, modelo inexistente, lacuna errada no prompt): para o dia inteiro (`PermanentError`),
  porque tentar de novo não resolve e esconderia todas as histórias;
- desconhecido: só a história falha (vai para `hidden = "erro"`, visível no resumo do dia).

Exemplo: o Gemini responde 429 duas vezes e depois responde certo: a história sai normal, com 3 chamadas.
"""

import asyncio
from typing import Any, Literal

from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    ModelTimeoutError,
    OutputParserException,
)
from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.types import RetryPolicy
from pydantic import ValidationError

ErrorKind = Literal["transient", "malformed", "permanent", "unknown"]

TRANSIENT = (ModelRateLimitError, ModelAPIError, ModelConnectionError, ModelTimeoutError, asyncio.TimeoutError,
             TimeoutError)
PERMANENT = (ModelAuthenticationError, ModelPermissionDeniedError, ModelNotFoundError, KeyError)


class MalformedOutput(Exception):
    """O LLM respondeu fora do formato duas vezes seguidas."""


class PermanentError(Exception):
    """Erro que tentar de novo não resolve: o dia para e nada é gravado."""


def classify(exc: BaseException) -> ErrorKind:
    # A ordem importa: um erro de autenticação do Google também pode herdar de ModelAPIError.
    if isinstance(exc, (PermanentError, *PERMANENT)):
        return "permanent"
    if isinstance(exc, (MalformedOutput, OutputParserException, ValidationError)):
        return "malformed"
    if isinstance(exc, TRANSIENT):
        return "transient"
    return "unknown"


def is_transient(exc: BaseException) -> bool:
    return classify(exc) == "transient"


def retry_policy(initial_interval: float = 2.0, max_attempts: int = 4) -> RetryPolicy:
    """Espera 2 s, 4 s, 8 s (com variação aleatória), até 30 s; só para erro passageiro."""
    return RetryPolicy(initial_interval=initial_interval, backoff_factor=2.0, max_interval=30.0,
                       max_attempts=max_attempts, jitter=initial_interval > 0, retry_on=is_transient)


FORMAT_RETRY = ("Sua resposta anterior veio fora do formato pedido ({error}). Responda de novo à mesma tarefa, só no "
                "formato pedido, preenchendo todos os campos obrigatórios.")


async def ask_structured(llm: Any, messages: list[BaseMessage]) -> Any:
    """Chama um LLM com saída estruturada. Resposta malformada (exceção de formato ou `None`): uma nova tentativa
    com o erro na conversa; se falhar de novo, `MalformedOutput`. Outros erros sobem como vieram (o RetryPolicy do
    nó cuida dos passageiros)."""
    error = None
    for attempt in range(2):
        extra = [HumanMessage(FORMAT_RETRY.format(error=error))] if attempt else []
        try:
            out = await llm.ainvoke(messages + extra)
        except (OutputParserException, ValidationError) as e:
            error = f"{type(e).__name__}: {str(e)[:300]}"
            continue
        if out is not None:
            return out
        error = "resposta vazia"
    raise MalformedOutput(error)
