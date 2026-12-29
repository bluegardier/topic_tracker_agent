"""Tópicos: listar, linha do tempo, parar/voltar a rastrear e apagar."""

from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query

from tracker.api.deps import ingest_conn, rw_conn
from tracker.api.models import DeleteOut, DeliveryOut, TopicOut, TopicPatch
from tracker.timeline import list_topics_view, topic_timeline_view
from tracker.topics import delete_topic

router = APIRouter(tags=["tópicos"])


@router.get("/topics", response_model=list[TopicOut])
def topics(rw: psycopg.Connection = Depends(rw_conn)):
    return list_topics_view(rw)


@router.get("/topics/{slug}/timeline", response_model=list[DeliveryOut])
def timeline(slug: str, since: date | None = None, until: date | None = None,
             rw: psycopg.Connection = Depends(rw_conn)):
    return topic_timeline_view(rw, slug, since, until)


@router.patch("/topics/{slug}", response_model=TopicOut)
def patch_topic(slug: str, body: TopicPatch, conn: psycopg.Connection = Depends(ingest_conn),
                rw: psycopg.Connection = Depends(rw_conn)):
    """`active = false`: a coleta e o grafo do dia param; a linha do tempo fica para consulta.
    Grava com ingestor_rw (dono de core.topic) e lê a vista com agent_rw (ingestor_rw não lê agent.*). A vista
    ainda não vê o UPDATE (outra transação, commit no fim da requisição): `active` vem do pedido."""
    if conn.execute("UPDATE core.topic SET active = %s WHERE slug = %s", (body.active, slug)).rowcount == 0:
        raise HTTPException(404, f"tópico não encontrado: {slug}")
    return next(t for t in list_topics_view(rw) if t["slug"] == slug) | {"active": body.active}


@router.delete("/topics/{slug}", response_model=DeleteOut)
def remove_topic(slug: str, confirm: str | None = Query(default=None, description="repita o slug para confirmar"),
                 conn: psycopg.Connection = Depends(ingest_conn)):
    """Apaga de vez o tópico e o que só ele trouxe (artigos, páginas, entregas, feedback). Não tem volta."""
    if confirm != slug:
        raise HTTPException(400, "apagar não tem volta: repita o slug em ?confirm=")
    return {"slug": slug, "deleted": delete_topic(conn, slug)}
