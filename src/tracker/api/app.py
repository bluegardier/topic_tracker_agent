"""Montagem da API: chave de acesso, rotas em /api/v1, request_id, worker da fila e o front (web/dist) se existir.

`create_app(...)` aceita falsos para os testes: LLM da conversa, gravador da ficha, checkpointer, pipeline e se o
worker sobe. Em produção, tudo vem do padrão (Gemini, Postgres, `tracker.pipeline.bootstrap_topic`).
"""

import asyncio
import logging
import os
import time
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from core.db.settings import DbSettings
from tracker.api import routes_conversations, routes_misc, routes_topics
from tracker.api.deps import require_key

log = logging.getLogger("tracker.api")
WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
PREFIX = "/api/v1"


def create_app(api_key: str | None = None, settings: DbSettings | None = None, llm=None, saver=None, taken=None,
               checkpointer=None, pipeline: Callable[..., dict] | None = None, start_worker: bool = True,
               bootstrap_days: int | None = None, web_dist: Path | None = WEB_DIST) -> FastAPI:
    load_dotenv()
    api_key = api_key or os.environ.get("TRACKER_API_KEY")
    if not api_key:  # falha fechada: sem chave configurada, a API não sobe aberta
        raise RuntimeError("defina TRACKER_API_KEY no .env antes de subir a API")
    settings = settings or DbSettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool = None
        if app.state.conversation is None:  # produção: checkpointer Postgres (conversas sobrevivem a reiniciar)
            from tracker.api.checkpointer import postgres_checkpointer
            saver_ckpt, pool = postgres_checkpointer(settings)
            app.state.conversation = _conversation(llm, saver, taken, saver_ckpt)
        task = None
        if start_worker:
            from tracker.worker import default_runners, worker_loop
            # só o tópico recém-criado; a rodada diária é do agendador (tracker.scheduler)
            task = asyncio.create_task(worker_loop(settings, default_runners(pipeline), ["bootstrap_topic"]))
        yield
        if task:
            task.cancel()
        if pool:
            pool.close()

    app = FastAPI(title="topic_tracker_agent", version="1", lifespan=lifespan, openapi_url=f"{PREFIX}/openapi.json",
                  docs_url=f"{PREFIX}/docs", redoc_url=None)
    app.state.api_key, app.state.settings = api_key, settings
    app.state.bootstrap_days = bootstrap_days or int(os.environ.get("TRACKER_BOOTSTRAP_DAYS", "14"))
    app.state.conversation = _conversation(llm, saver, taken, checkpointer) if checkpointer is not None else None

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        """Cada requisição ganha um id (X-Request-ID), que vai para o log e para o metadata das execuções do
        LangGraph: é o fio para achar o que aconteceu numa requisição."""
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        request.state.request_id = rid
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        log.info("%s %s %s %d %.0f ms", rid, request.method, request.url.path, response.status_code,
                 (time.perf_counter() - start) * 1000)
        return response

    @app.exception_handler(LookupError)
    async def not_found(request: Request, exc: LookupError):
        return JSONResponse(status_code=404, content={"detail": str(exc).strip("'\"")})

    @app.get(f"{PREFIX}/health", tags=["saúde"])
    def health():
        return {"ok": True}

    for module in (routes_topics, routes_conversations, routes_misc):
        app.include_router(module.router, prefix=PREFIX, dependencies=[Depends(require_key)])

    if web_dist is not None and (web_dist / "index.html").exists():
        @app.get("/{path:path}", include_in_schema=False)
        def front(path: str):
            """O front já construído (npm run build). Caminho que não é arquivo devolve o index (rotas do React)."""
            if path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "rota não encontrada"})
            file = (web_dist / path).resolve()
            if path and file.is_file() and web_dist.resolve() in file.parents:
                return FileResponse(file)
            return FileResponse(web_dist / "index.html")

    return app


def _conversation(llm, saver, taken, checkpointer):
    from tracker.conversation import build_conversation_graph, db_saver, db_taken
    return build_conversation_graph(llm, taken=taken or db_taken, saver=saver or db_saver, checkpointer=checkpointer)
