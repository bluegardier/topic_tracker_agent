"""Resumo do dia, feedback e tarefas em segundo plano."""

from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException

from tracker import jobs
from tracker.api.deps import rw_conn
from tracker.api.models import DigestBlock, FeedbackIn, FeedbackOut, JobOut
from tracker.feedback import add_feedback
from tracker.timeline import day_digest

router = APIRouter()


@router.get("/digest", response_model=list[DigestBlock], tags=["resumo"])
def digest(day: date | None = None, rw: psycopg.Connection = Depends(rw_conn)):
    return day_digest(rw, day or date.today())


@router.post("/feedback", response_model=FeedbackOut, status_code=201, tags=["feedback"])
def feedback(body: FeedbackIn, rw: psycopg.Connection = Depends(rw_conn)):
    return add_feedback(rw, body.delivery_id, body.kind, body.category_suggested, body.note).__dict__


@router.get("/jobs", response_model=list[JobOut], tags=["tarefas"])
def list_jobs(limit: int = 20, rw: psycopg.Connection = Depends(rw_conn)):
    return [j.__dict__ for j in jobs.list_recent(rw, min(max(limit, 1), 100))]


@router.get("/jobs/{job_id}", response_model=JobOut, tags=["tarefas"])
def get_job(job_id: int, rw: psycopg.Connection = Depends(rw_conn)):
    job = jobs.get(rw, job_id)
    if job is None:
        raise HTTPException(404, f"tarefa não encontrada: {job_id}")
    return job.__dict__
