"""Camada de dados do T3 (fila, feedback, linha do tempo, resumo do dia, pipeline) no Postgres local, numa transação
desfeita no fim. Conexão admin: o teste cria tópico (core) e entregas (agent) na mesma transação."""

from datetime import date

import psycopg
import pytest

from core.db.settings import DbSettings
from tracker import jobs
from tracker.delivery import save_day_run, save_delivery
from tracker.feedback import add_feedback, list_feedback
from tracker.pipeline import bootstrap_topic
from tracker.schemas import NewFact, StoryUpdate
from tracker.timeline import day_digest, topic_timeline_view
from tracker.topics import add_topic

DAY = date(2026, 12, 14)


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


def test_job_queue_claim_fail_and_requeue(conn):
    conn.execute("UPDATE agent.job SET status = 'done' WHERE status IN ('queued', 'running')")
    a = jobs.enqueue(conn, "bootstrap_topic", params={"days": 7})
    b = jobs.enqueue(conn, "bootstrap_topic")
    assert jobs.claim_next(conn).job_id == a.job_id
    assert jobs.claim_next(conn).job_id == b.job_id
    assert jobs.claim_next(conn) is None
    jobs.set_step(conn, a.job_id, "coleta", {"coleta": {"google_news": 12}})
    jobs.set_step(conn, a.job_id, "transform", {"transform": {"articles": 3}})
    jobs.finish(conn, a.job_id)
    got = jobs.get(conn, a.job_id)
    assert got.status == "done" and set(got.progress) == {"coleta", "transform"} and got.params == {"days": 7}
    assert jobs.requeue_stale(conn) == 1  # b ficou "running" (a API caiu): volta para a fila
    assert jobs.get(conn, b.job_id).status == "queued"
    jobs.fail(conn, jobs.claim_next(conn).job_id, "boom")  # 2ª tentativa de b: volta para a fila, com espera (T4)
    got = jobs.get(conn, b.job_id)
    assert got.status == "queued" and got.not_before is not None and jobs.list_recent(conn, 2)[0].job_id == b.job_id


def delivery(conn) -> tuple[int, int]:
    row = conn.execute("SELECT s.story_id, a.article_id FROM core.story s, core.article a LIMIT 1").fetchone()
    if row is None:
        pytest.skip("banco sem histórias")
    story_id, article_id = row
    add_topic(conn, "t3_teste", "Teste T3", [("en", "teste")])
    update = StoryUpdate(story_id=story_id, headline="Manchete", summary="Resumo.", category="oficial",
                         novelty="new", importance="alta", confidence=0.8, sources=["gn:x"],
                         new_facts=[NewFact(text="Fato.", quote="trecho", source="1", status="confirmado")])
    articles = [{"n": 1, "key": "gn:x", "article_id": article_id}]
    return save_delivery(conn, "t3_teste", DAY, update, articles), article_id


def test_feedback_shows_up_in_timeline(conn):
    delivery_id, article_id = delivery(conn)
    add_feedback(conn, delivery_id, "repetida", note="já tinha chegado")
    add_feedback(conn, delivery_id, "categoria_errada", category_suggested="rumor")
    with pytest.raises(ValueError):
        add_feedback(conn, delivery_id, "categoria_errada")
    with pytest.raises(LookupError):
        add_feedback(conn, -1, "util")
    items = topic_timeline_view(conn, "t3_teste")
    assert len(items) == 1
    d = items[0]
    assert d["facts"][0]["text"] == "Fato." and d["sources"][0]["article_id"] == article_id and d["verified"]
    assert [f["kind"] for f in d["feedback"]] == ["repetida", "categoria_errada"]
    assert topic_timeline_view(conn, "t3_teste", since=date(2026, 12, 15)) == []
    assert {f.kind for f in list_feedback(conn, ["repetida"]) if f.delivery_id == delivery_id} == {"repetida"}
    with pytest.raises(LookupError):
        topic_timeline_view(conn, "nao_existe")


def test_day_digest_reads_day_run(conn):
    delivery(conn)
    save_day_run(conn, "t3_teste", DAY, stories=4, delivered=1, hidden=["repeat", "repeat", "misc"], errors=[],
                 warnings=["história 1: crítico malformado"])
    block = next(b for b in day_digest(conn, DAY) if b["topic"] == "t3_teste")
    assert block["run"]["hidden"] == {"repeat": 2, "misc": 1} and block["run"]["stories"] == 4
    assert [d["headline"] for d in block["deliveries"]] == ["Manchete"]
    conn.execute("UPDATE core.topic SET active = false WHERE slug = 't3_teste'")
    assert all(b["topic"] != "t3_teste" for b in day_digest(conn, DAY))


def test_bootstrap_runs_ingest_then_day_graph(db_available):
    steps, calls = [], {}

    def ingest(conn, topic, since, until, on_step):
        calls["ingest"] = (topic.slug, since, until)
        on_step("coleta", {"coleta": {"google_news": 3}})
        return {"coleta": {"google_news": 3}}

    def day_runner(slug, day, settings, config_extra):
        calls["day"] = (slug, day, config_extra)
        return {"historias": 2, "entregues": 1, "ocultas": 1, "erros": 0}

    out = bootstrap_topic("divinity", days=7, on_step=lambda s, i: steps.append(s), today=DAY, ingest=ingest,
                          day_runner=day_runner, metadata={"job_id": 9})
    assert calls["ingest"] == ("divinity", date(2026, 12, 7), DAY) and calls["day"][2] == {"metadata": {"job_id": 9}}
    assert steps == ["coleta", "grafo_do_dia", "grafo_do_dia"] and out["grafo_do_dia"]["entregues"] == 1


def test_feedback_export_builds_candidate_cases(conn):
    import tomllib

    from tracker.golden.feedback_export import candidates, to_toml

    delivery_id, _ = delivery(conn)
    add_feedback(conn, delivery_id, "util")
    add_feedback(conn, delivery_id, "repetida", note='já veio "ontem"')
    add_feedback(conn, delivery_id, "categoria_errada", category_suggested="rumor")
    mine = [c for c in candidates(conn) if c["delivery_id"] == delivery_id]
    assert [c["feedback"] for c in mine] == ["repetida", "categoria_errada"]  # útil não vira caso
    assert mine[0]["suggested_novelty"] == "repeat" and mine[1]["suggested_category"] == "rumor"
    assert mine[0]["articles"] and mine[0]["articles"][0].startswith(("gn:", "url:"))
    parsed = tomllib.loads(to_toml(mine))["case"]
    assert parsed[0]["note"] == 'já veio "ontem"' and parsed[1]["golden"] == "triagem"


def test_run_errors_are_replaced_when_day_runs_again(conn):
    from tracker.delivery import save_run_errors

    add_topic(conn, "t4_erros", "Teste T4", [("en", "teste")])
    day = date(2026, 12, 14)
    save_run_errors(conn, "t4_erros", day, [{"story_id": 1, "node": None, "kind": "transient", "message": "429"},
                                            {"story_id": 2, "node": None, "kind": "unknown", "message": "x"}])
    save_run_errors(conn, "t4_erros", day, [{"story_id": 2, "node": None, "kind": "unknown", "message": "x"}])
    rows = conn.execute("SELECT r.story_id, r.kind FROM agent.run_error r JOIN core.topic t USING (topic_id) "
                        "WHERE t.slug = 't4_erros'").fetchall()
    assert rows == [(2, "unknown")]
