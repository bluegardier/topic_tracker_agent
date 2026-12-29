"""T4: nova tentativa com espera crescente, caixa de falhas (dead), chave única da tarefa diária, dias pendentes e
o `drain` do agendador. Banco local numa transação desfeita no fim (dentro dela, now() não anda: a espera é
"vencida" à mão com UPDATE)."""

from contextlib import nullcontext
from datetime import date, timedelta

import psycopg
import pytest

from core.db.settings import DbSettings
from tracker import jobs
from tracker.pipeline import daily_topic, pending_days
from tracker.schemas import SearchQuery, TopicSpec
from tracker.topic_spec import save_spec
from tracker.worker import drain, run_one

SPEC = TopicSpec(slug="t4_fila", name="Teste T4", entities=["Teste"], exclusions=[], interests=[],
                 queries=[SearchQuery(edition="pt", term="teste t4")])
KIND = ["daily_topic"]


@pytest.fixture
def conn():
    try:
        c = psycopg.connect(DbSettings().conninfo("admin"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    try:
        c.execute("UPDATE agent.job SET status = 'done' WHERE status IN ('queued', 'running')")
        yield c
    finally:
        c.rollback()
        c.close()


def topic_id(conn) -> int:
    save_spec(conn, SPEC, approved=True, request="r", origin="conversa")
    return conn.execute("SELECT topic_id FROM core.topic WHERE slug = 't4_fila'").fetchone()[0]


def due(conn) -> None:
    conn.execute("UPDATE agent.job SET not_before = now() - interval '1 second' WHERE not_before IS NOT NULL")


def waited_minutes(conn, job_id) -> float:
    return conn.execute("SELECT extract(epoch FROM not_before - now()) / 60 FROM agent.job WHERE job_id = %s",
                        (job_id,)).fetchone()[0]


def test_backoff_grows_then_dead_letter(conn):
    job = jobs.enqueue_once(conn, "daily_topic", topic_id(conn), {"slug": "t4_fila", "run_date": "2030-01-10"})
    waits = []
    for _ in range(jobs.MAX_ATTEMPTS):
        assert jobs.claim_next(conn, KIND).job_id == job.job_id
        status = jobs.fail(conn, job.job_id, "Google fora do ar")
        if status == "queued":
            waits.append(round(waited_minutes(conn, job.job_id)))
            assert jobs.claim_next(conn, KIND) is None  # ainda esperando
            due(conn)
    assert waits == [1, 5] and status == "dead" and jobs.get(conn, job.job_id).attempts == 3
    assert jobs.claim_next(conn, KIND) is None  # a caixa de falhas não volta para a fila sozinha


def test_permanent_error_fails_without_retry(conn):
    job = jobs.enqueue_once(conn, "daily_topic", topic_id(conn), {"slug": "t4_fila", "run_date": "2030-01-10"})
    jobs.claim_next(conn, KIND)
    assert jobs.fail(conn, job.job_id, "chave inválida", retry=False) == "failed"


def test_enqueue_once_per_topic_and_run_date(conn):
    tid = topic_id(conn)
    assert jobs.enqueue_once(conn, "daily_topic", tid, {"slug": "t4_fila", "run_date": "2030-01-10"}) is not None
    assert jobs.enqueue_once(conn, "daily_topic", tid, {"slug": "t4_fila", "run_date": "2030-01-10"}) is None
    assert jobs.enqueue_once(conn, "daily_topic", tid, {"slug": "t4_fila", "run_date": "2030-01-11"}) is not None


def test_claim_filters_by_kind(conn):
    jobs.enqueue(conn, "bootstrap_topic", params={"slug": "x"})
    assert jobs.claim_next(conn, KIND) is None
    assert jobs.claim_next(conn, ["bootstrap_topic"]).kind == "bootstrap_topic"


def day_run(conn, tid, day):
    conn.execute("INSERT INTO agent.day_run (topic_id, day, stories, delivered) VALUES (%s, %s, 0, 0)", (tid, day))


def test_pending_days_catch_up_window(conn):
    tid, run = topic_id(conn), date(2030, 1, 10)
    assert pending_days(conn, tid, run) == [date(2030, 1, 3) + timedelta(days=i) for i in range(7)]  # nunca rodou
    day_run(conn, tid, date(2030, 1, 7))
    assert pending_days(conn, tid, run) == [date(2030, 1, 8), date(2030, 1, 9)]  # depois do último rodado
    day_run(conn, tid, date(2030, 1, 9))
    assert pending_days(conn, tid, run) == []  # ontem já rodou
    assert pending_days(conn, tid, date(2030, 2, 1), max_days=3) == [date(2030, 1, 29), date(2030, 1, 30),
                                                                     date(2030, 1, 31)]  # máquina desligada


def test_daily_topic_collects_window_once_and_runs_days_in_order():
    try:
        psycopg.connect(DbSettings().conninfo("agent_ro"), connect_timeout=3).close()
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    windows, days, steps = [], [], []

    def ingest(conn, topic, since, until, on_step):
        windows.append((since, until))
        return {"coleta": {"google_news:ok": 2}}

    def runner(slug, day, settings, config_extra):
        days.append((day, config_extra["metadata"]["day"]))
        return {"historias": 1, "entregues": 1, "ocultas": 0, "erros": 0}

    out = daily_topic("divinity", run_date=date(2030, 1, 10), max_days=3, ingest=ingest, day_runner=runner,
                      on_step=lambda s, i: steps.append(s), metadata={"job_id": 1})
    assert windows == [(date(2030, 1, 7), date(2030, 1, 9))]
    assert [d for d, _ in days] == [date(2030, 1, 7), date(2030, 1, 8), date(2030, 1, 9)]
    assert steps[0] == "dias" and steps[-1] == "dia 2030-01-09" and set(out["dias"]) == {"2030-01-07", "2030-01-08",
                                                                                           "2030-01-09"}


def test_drain_waits_for_retry_and_stops_when_queue_is_empty(conn):
    job = jobs.enqueue_once(conn, "daily_topic", topic_id(conn), {"slug": "t4_fila", "run_date": "2030-01-10"})
    calls = []

    def flaky(params, on_step, metadata):
        calls.append(metadata["job_id"])
        if len(calls) == 1:
            raise RuntimeError("Google fora do ar")
        on_step("coleta", {"coleta": {"ok": 1}})

    slept, now = [], [0.0]

    def sleep(seconds):  # "passa o tempo": a espera vence
        slept.append(seconds)
        now[0] += seconds
        due(conn)

    ran = drain(None, {"daily_topic": flaky}, KIND, deadline=3600, connect=lambda s: nullcontext(conn),
                sleep=sleep, clock=lambda: now[0])
    assert [j.status for j in ran] == ["queued", "done"] and calls == [job.job_id, job.job_id] and len(slept) == 1
    assert 50 <= slept[0] <= 70  # esperou o not_before (1 min), não ficou consultando a cada 2 s


def test_run_one_marks_dead_after_max_attempts(conn):
    jobs.enqueue_once(conn, "daily_topic", topic_id(conn), {"slug": "t4_fila", "run_date": "2030-01-10"})
    boom = {"daily_topic": lambda p, **kw: (_ for _ in ()).throw(RuntimeError("sempre"))}
    statuses = []
    for _ in range(jobs.MAX_ATTEMPTS):
        statuses.append(run_one(None, boom, lambda s: nullcontext(conn), KIND).status)
        due(conn)
    assert statuses == ["queued", "queued", "dead"]


def test_scheduler_enqueues_once_per_active_topic(conn):
    from tracker.scheduler import enqueue_day

    topic_id(conn)
    conn.execute("UPDATE core.topic SET active = false WHERE slug <> 't4_fila'")
    first = enqueue_day(conn, date(2030, 1, 10))
    assert [j.params for j in first] == [{"slug": "t4_fila", "run_date": "2030-01-10"}]
    assert enqueue_day(conn, date(2030, 1, 10)) == []  # agendador rodou duas vezes no dia: nada novo


def test_requeue_stale_only_touches_own_kind(conn):
    boot = jobs.enqueue(conn, "bootstrap_topic", params={"slug": "x"})
    daily = jobs.enqueue_once(conn, "daily_topic", topic_id(conn), {"slug": "t4_fila", "run_date": "2030-01-10"})
    jobs.claim_next(conn, ["bootstrap_topic"])
    jobs.claim_next(conn, KIND)
    assert jobs.requeue_stale(conn, KIND) == 1  # o agendador não mexe na tarefa que a API está rodando
    assert jobs.get(conn, boot.job_id).status == "running" and jobs.get(conn, daily.job_id).status == "queued"


def test_daily_report_rate_counts_only_rated_deliveries():
    from tracker.golden.daily_report import END, START, render, update_doc

    items = [{"day": date(2026, 12, 30), "topics": 3, "stories": 50, "delivered": 10, "hidden": 40, "errors": 0,
              "rated": 5, "repeated": 1, "useful": 4, "irrelevant": 0}]
    table = render(items)
    assert "Taxa de repetida: 1/5 = 20% (alvo ≤10%): ACIMA do alvo." in table and "(50% de cobertura)" in table
    assert "sem feedback ainda" in render([items[0] | {"rated": 0, "repeated": 0, "useful": 0}])
    doc = f"antes\n{START}\nvelho\n{END}\ndepois"
    assert update_doc(doc, "novo") == f"antes\n{START}\nnovo\n{END}\ndepois"
