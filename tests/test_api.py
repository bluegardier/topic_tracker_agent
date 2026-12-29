"""API do T3 com TestClient: chave, conversa até o 202, feedback, parar e apagar tópico, worker. Banco local numa
transação desfeita no fim (as duas conexões da API viram a mesma conexão admin); LLM e pipeline falsos."""

from contextlib import nullcontext
from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver

from core.db.settings import DbSettings
from tracker import jobs
from tracker.api.app import create_app
from tracker.api.deps import ingest_conn, rw_conn
from tracker.worker import run_one
from tracker.delivery import save_delivery
from tracker.schemas import NewFact, SearchQuery, StoryUpdate, TopicSpec
from tracker.topic_spec import save_spec

KEY = {"X-API-Key": "segredo"}
SPEC = TopicSpec(slug="t3_api", name="Teste API", entities=["Teste"], exclusions=["Outro"], interests=["datas"],
                 queries=[SearchQuery(edition="pt", term="teste api"), SearchQuery(edition="en", term="api test")])


class FakeLlm:
    def __init__(self, *answers):
        self.answers = list(answers)

    def invoke(self, messages):
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


@pytest.fixture
def conn():
    try:
        c = psycopg.connect(DbSettings().conninfo("admin"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    try:
        yield c
    finally:
        c.rollback()
        c.close()


def client(conn, llm=None) -> TestClient:
    def saver(spec, request):
        save_spec(conn, spec, approved=True, request=request, origin="conversa")

    app = create_app(api_key="segredo", llm=llm or FakeLlm(SPEC), saver=saver, taken=set, checkpointer=MemorySaver(),
                     start_worker=False, bootstrap_days=7, web_dist=None)
    app.dependency_overrides[rw_conn] = lambda: conn
    app.dependency_overrides[ingest_conn] = lambda: conn
    return TestClient(app)


def test_key_is_required(conn):
    c = client(conn)
    assert c.get("/api/v1/topics").status_code == 401
    assert c.get("/api/v1/topics", headers={"X-API-Key": "errada"}).status_code == 401
    assert c.get("/api/v1/health").status_code == 200
    r = c.get("/api/v1/topics", headers=KEY)
    assert r.status_code == 200 and "X-Request-ID" in r.headers


def test_without_key_configured_api_refuses_to_start(monkeypatch):
    monkeypatch.delenv("TRACKER_API_KEY", raising=False)
    monkeypatch.setattr("tracker.api.app.load_dotenv", lambda: None)
    with pytest.raises(RuntimeError):
        create_app(checkpointer=MemorySaver(), start_worker=False)


def test_conversation_until_yes_enqueues_bootstrap_with_202(conn):
    c = client(conn)
    r = c.post("/api/v1/conversations", json={"request": "quero acompanhar o teste"}, headers=KEY)
    body = r.json()
    assert r.status_code == 200 and body["status"] == "confirm" and body["spec"]["slug"] == "t3_api"
    cid = body["conversation_id"]
    r = c.post(f"/api/v1/conversations/{cid}/reply", json={"text": "s"}, headers=KEY)
    body = r.json()
    assert r.status_code == 202 and body["status"] == "saved" and body["topic"] == "t3_api"
    assert r.headers["Location"] == f"/api/v1/jobs/{body['job_id']}"
    job = c.get(f"/api/v1/jobs/{body['job_id']}", headers=KEY).json()
    assert job["status"] == "queued" and job["params"]["slug"] == "t3_api" and job["params"]["days"] == 7
    again = c.get(f"/api/v1/conversations/{cid}", headers=KEY).json()
    assert again["status"] == "saved" and again["job_id"] == body["job_id"]
    assert c.post(f"/api/v1/conversations/{cid}/reply", json={"text": "s"}, headers=KEY).status_code == 409
    assert any(t["slug"] == "t3_api" for t in c.get("/api/v1/topics", headers=KEY).json())


def test_correction_goes_back_as_new_proposal_and_unknown_conversation_is_404(conn):
    second = SPEC.model_copy(update={"name": "Teste API corrigido"})
    c = client(conn, FakeLlm(SPEC, second))
    cid = c.post("/api/v1/conversations", json={"request": "quero o teste"}, headers=KEY).json()["conversation_id"]
    body = c.post(f"/api/v1/conversations/{cid}/reply", json={"text": "troque o nome"}, headers=KEY).json()
    assert body["status"] == "confirm" and body["spec"]["name"] == "Teste API corrigido" and body["turns"] == 1
    assert c.post("/api/v1/conversations/nao-existe/reply", json={"text": "s"}, headers=KEY).status_code == 404


def delivery_id(conn) -> int:
    row = conn.execute("SELECT story_id FROM core.story LIMIT 1").fetchone()
    if row is None:
        pytest.skip("banco sem histórias")
    save_spec(conn, SPEC, approved=True, request="r", origin="conversa")
    update = StoryUpdate(story_id=row[0], headline="Manchete", summary="Resumo.", category="oficial", novelty="new",
                         importance="alta", confidence=0.8, sources=[],
                         new_facts=[NewFact(text="Fato.", quote="trecho", source="1", status="confirmado")])
    return save_delivery(conn, "t3_api", date(2026, 12, 14), update, [])


def test_feedback_timeline_and_digest(conn):
    c = client(conn)
    did = delivery_id(conn)
    r = c.post("/api/v1/feedback", json={"delivery_id": did, "kind": "repetida", "note": "já veio"}, headers=KEY)
    assert r.status_code == 201
    bad = c.post("/api/v1/feedback", json={"delivery_id": did, "kind": "ruim"}, headers=KEY)
    assert bad.status_code == 422
    assert c.post("/api/v1/feedback", json={"delivery_id": did, "kind": "categoria_errada"},
                  headers=KEY).status_code == 422
    assert c.post("/api/v1/feedback", json={"delivery_id": -1, "kind": "util"}, headers=KEY).status_code == 404
    items = c.get("/api/v1/topics/t3_api/timeline", headers=KEY).json()
    assert items[0]["feedback"][0]["kind"] == "repetida" and items[0]["facts"][0]["text"] == "Fato."
    assert c.get("/api/v1/topics/nao_existe/timeline", headers=KEY).status_code == 404
    digest = c.get("/api/v1/digest", params={"day": "2026-12-14"}, headers=KEY).json()
    assert any(b["topic"] == "t3_api" and b["deliveries"] for b in digest)


def test_patch_stops_tracking_and_delete_needs_confirmation(conn):
    c = client(conn)
    save_spec(conn, SPEC, approved=True, request="r", origin="conversa")
    r = c.patch("/api/v1/topics/t3_api", json={"active": False}, headers=KEY)
    assert r.status_code == 200 and r.json()["active"] is False
    assert c.patch("/api/v1/topics/nao_existe", json={"active": False}, headers=KEY).status_code == 404
    assert c.delete("/api/v1/topics/t3_api", headers=KEY).status_code == 400
    assert c.delete("/api/v1/topics/t3_api", params={"confirm": "outro"}, headers=KEY).status_code == 400
    r = c.delete("/api/v1/topics/t3_api", params={"confirm": "t3_api"}, headers=KEY)
    assert r.status_code == 200 and all(t["slug"] != "t3_api" for t in c.get("/api/v1/topics", headers=KEY).json())


def test_worker_runs_job_records_steps_and_survives_failure(conn):
    conn.execute("UPDATE agent.job SET status = 'done' WHERE status IN ('queued', 'running')")
    ok = jobs.enqueue(conn, "bootstrap_topic", params={"slug": "a", "days": 3})
    bad = jobs.enqueue(conn, "bootstrap_topic", params={"slug": "b"})
    seen = []

    def pipeline(slug, days, on_step, metadata):
        seen.append((slug, days, metadata["job_id"]))
        on_step("coleta", {"coleta": {"google_news": 5}})
        if slug == "b":
            raise RuntimeError("Google fora do ar")

    connect = lambda settings: nullcontext(conn)  # noqa: E731
    runners = {"bootstrap_topic": lambda p, **kw: pipeline(p["slug"], days=p.get("days", 14), **kw)}
    assert run_one(None, runners, connect).status == "done"
    failed = run_one(None, runners, connect)
    assert failed.status == "queued" and failed.not_before and "Google fora do ar" in failed.error  # nova tentativa
    assert run_one(None, runners, connect) is None  # ainda esperando o not_before
    assert seen == [("a", 3, ok.job_id), ("b", 14, bad.job_id)]
    assert jobs.get(conn, ok.job_id).progress == {"coleta": {"google_news": 5}}
