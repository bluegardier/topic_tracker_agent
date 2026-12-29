"""Conversa de criação de tópico pela web: o grafo de `tracker.conversation`, pausado no `interrupt` entre uma
requisição e outra (o estado fica no checkpointer, chave = conversation_id).

    POST /conversations {request}          -> pergunta ou ficha para confirmar
    POST /conversations/{id}/reply {text}  -> próxima pausa; com "s" a ficha é gravada e a coleta entra na fila (202)
"""

import uuid

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from langgraph.types import Command

from tracker import jobs
from tracker.api.deps import rw_conn
from tracker.api.models import ConversationOut, ConversationReply, ConversationStart
from tracker.conversation import MAX_TURNS, new_conversation

router = APIRouter(tags=["conversa"])


def _config(request: Request, cid: str) -> dict:
    return {"configurable": {"thread_id": cid}, "run_name": "conversa de tópico",
            "metadata": {"conversation_id": cid, "request_id": getattr(request.state, "request_id", None)}}


def _pending(values: dict, interrupts) -> dict | None:
    return interrupts[0].value if interrupts else None


def _answer(request: Request, response: Response, rw: psycopg.Connection, cid: str, values: dict,
            pause: dict | None, enqueue: bool = True) -> ConversationOut:
    base = {"conversation_id": cid, "turns": values.get("turns", 0), "max_turns": MAX_TURNS}
    if pause is not None:
        return ConversationOut(**base, status=pause["kind"], text=pause["text"], spec=pause.get("spec"))
    status = values.get("status")
    if status == "saved":
        slug = values["draft"].slug
        job = jobs.find_by_param(rw, "conversation_id", cid)
        if job is None and enqueue:  # a conversa acabou de terminar: a coleta do tópico novo entra na fila
            row = rw.execute("SELECT topic_id FROM core.topic WHERE slug = %s", (slug,)).fetchone()
            job = jobs.enqueue(rw, "bootstrap_topic", row[0] if row else None,
                               {"slug": slug, "days": request.app.state.bootstrap_days, "conversation_id": cid})
            response.status_code = 202
            response.headers["Location"] = f"/api/v1/jobs/{job.job_id}"
        job_id = job.job_id if job else None
        return ConversationOut(**base, status="saved", topic=slug, job_id=job_id,
                               text=f"Ficha gravada. Coletando as notícias de {slug} (tarefa {job_id}).")
    if status == "cancelled":
        return ConversationOut(**base, status="cancelled", text="Cancelado: nada foi gravado.")
    text = values["messages"][-1].content if values.get("messages") else "Conversa encerrada."
    return ConversationOut(**base, status="gave_up", text=text)


@router.post("/conversations", response_model=ConversationOut)
def start(body: ConversationStart, request: Request, response: Response, rw: psycopg.Connection = Depends(rw_conn)):
    cid = str(uuid.uuid4())
    out = request.app.state.conversation.invoke(new_conversation(body.request), _config(request, cid))
    return _answer(request, response, rw, cid, out, _pending(out, out.get("__interrupt__")))


@router.post("/conversations/{cid}/reply", response_model=ConversationOut)
def reply(cid: str, body: ConversationReply, request: Request, response: Response,
          rw: psycopg.Connection = Depends(rw_conn)):
    graph, config = request.app.state.conversation, _config(request, cid)
    state = graph.get_state(config)
    if not state.values:
        raise HTTPException(404, f"conversa não encontrada: {cid}")
    if not state.next:
        raise HTTPException(409, "a conversa já terminou")
    out = graph.invoke(Command(resume=body.text), config)
    return _answer(request, response, rw, cid, out, _pending(out, out.get("__interrupt__")))


@router.get("/conversations/{cid}", response_model=ConversationOut)
def get(cid: str, request: Request, response: Response, rw: psycopg.Connection = Depends(rw_conn)):
    state = request.app.state.conversation.get_state(_config(request, cid))
    if not state.values:
        raise HTTPException(404, f"conversa não encontrada: {cid}")
    interrupts = getattr(state, "interrupts", None) or [i for t in state.tasks for i in t.interrupts]
    return _answer(request, response, rw, cid, state.values, _pending(state.values, interrupts), enqueue=False)
