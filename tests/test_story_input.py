"""Ferramentas do T2 (story_input, topic_timeline, save_delivery) e a conferência de fontes."""

from datetime import date, datetime, timezone

import psycopg
import pytest

from core.db.settings import DbSettings
from tracker.delivery import save_delivery
from tracker.golden.novelty import load, synthetic_items
from tracker.golden.novelty_score import always_deliver, case_input, report
from tracker.grounding import check_facts, quote_in, resolve_source
from tracker.schemas import NewFact, StoryUpdate
from tracker.story_input import stories_of_day, story_input, topic_timeline
from tracker.topics import add_topic

ARTICLES = [
    {"n": 1, "key": "gn:a", "title": "Larian sets date for Divinity gameplay",
     "text": "The Divinity gameplay reveal will occur on April 22, 2027, at PAX East in Boston."},
    {"n": 2, "key": "gn:b", "title": "Divinity ganha data de revelação", "text": None},
]


def fact(quote, source="1"):
    return NewFact(text="x", quote=quote, source=source, status="confirmado")


def test_quote_tolerates_case_curly_quotes_and_ellipsis():
    assert quote_in("the divinity gameplay reveal will occur", ARTICLES[0]["text"])
    assert quote_in("Divinity gameplay reveal ... at PAX East", ARTICLES[0]["text"])
    assert quote_in("Larian’s", "Larian's new game")
    real = 'will feature "No trickery, no trailers [and] no in-game engine renders" and will consist of "Pure unedited'
    assert quote_in('No trickery, no trailers [and] no in-game engine renders and will consist of "Pure unedited', real)
    assert not quote_in("at PAX East ... Divinity gameplay reveal", ARTICLES[0]["text"])  # fora de ordem


def test_check_facts_flags_missing_quote_wrong_source_and_short_quote():
    ok = fact("will occur on April 22, 2027")
    invented = fact("will launch on March 1, 2027")
    ghost = fact("will occur on April 22, 2027", source="9")
    short = fact("2027")
    title_only = fact("Divinity ganha data de revelação", source="2")
    errors = check_facts([ok, invented, ghost, short, title_only], ARTICLES)
    assert len(errors) == 3
    assert errors[0].startswith("fato 2: trecho não está no artigo 1")
    assert "não existe" in errors[1] and "curto demais" in errors[2]


def test_resolve_source_accepts_number_or_key():
    assert resolve_source("2", ARTICLES)["key"] == "gn:b"
    assert resolve_source("artigo 1", ARTICLES)["key"] == "gn:a"
    assert resolve_source("gn:b", ARTICLES)["n"] == 2
    assert resolve_source("7", ARTICLES) is None


def test_case_input_is_teacher_forced_and_numbered():
    golden = load()
    items = synthetic_items()
    syn = [c for c in golden.cases if c.synthetic]
    later = syn[-1]
    inp = case_input(golden, later, items, {})
    assert [a["n"] for a in inp["articles"]] == list(range(1, len(inp["articles"]) + 1))
    prior = [f.text for c in golden.cases if c.topic == later.topic and (c.day, c.id) < (later.day, later.id)
             for f in c.facts]
    assert [t["text"] for t in inp["timeline"]][-len(prior):] == prior if prior else True


def test_always_deliver_never_hides_and_report_counts_it():
    golden = load()
    cases = [c for c in golden.cases if c.synthetic]
    inputs = {c.id: case_input(golden, c, synthetic_items(), {}) for c in cases}
    preds = {c.id: {"id": c.id, **always_deliver(golden, c, None, inputs[c.id]).model_dump()} for c in cases}
    text = report("sempre_entrega", cases, inputs, preds, "todos")
    n_deliver = sum(c.novelty != "repeat" for c in cases)
    assert f"previsto repeat): 0/{n_deliver} = 0.00" in text


@pytest.fixture
def ingestor():
    try:
        c = psycopg.connect(DbSettings().conninfo("ingestor_rw"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    try:
        yield c
    finally:
        c.rollback()
        c.close()


def test_story_input_reads_only_the_day_and_orders_official_first(ingestor):
    topic = add_topic(ingestor, "teste_story_input", "Teste", [("en", "x")])
    day = datetime(2026, 12, 14, 9, tzinfo=timezone.utc)
    ids = []
    for gn, when, official, text in (("t1", day, False, "texto um"), ("t2", day, True, "aviso oficial"),
                                     ("t3", day.replace(day=13), False, "ontem")):
        (aid,) = ingestor.execute(
            "INSERT INTO core.article (gn_id, url, domain, title, language, published_at, first_seen_at, text, official) "
            "VALUES (%s, 'https://x', 'x', %s, 'en', %s, %s, %s, %s) RETURNING article_id",
            (f"teste_{gn}", f"manchete {gn}", when, when, text, official),
        ).fetchone()
        ids.append(aid)
    (sid,) = ingestor.execute(
        "INSERT INTO core.story (topic_id, method, leader_article_id, started_at, last_article_at, n_articles) "
        "VALUES (%s, 'centroid-v2', %s, %s, %s, 3) RETURNING story_id",
        (topic.topic_id, ids[2], day, day),
    ).fetchone()
    for aid in ids:
        ingestor.execute("INSERT INTO core.story_article (story_id, article_id, topic_id, method) "
                         "VALUES (%s, %s, %s, 'centroid-v2')", (sid, aid, topic.topic_id))
    assert stories_of_day(ingestor, "teste_story_input", date(2026, 12, 14)) == [sid]
    s = story_input(ingestor, sid, date(2026, 12, 14))
    assert s["n_articles"] == 2 and [a["title"] for a in s["articles"]] == ["manchete t2", "manchete t1"]
    assert s["articles"][0]["official"] is True and s["articles"][0]["n"] == 1


def test_save_delivery_is_idempotent_and_feeds_the_timeline():
    try:
        rw = psycopg.connect(DbSettings().conninfo("agent_rw"), connect_timeout=3)
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    try:
        if rw.execute("SELECT 1 FROM core.topic WHERE slug = 'divinity'").fetchone() is None:
            pytest.skip("tópico divinity não existe neste banco")
        (sid,) = rw.execute("SELECT story_id FROM core.story s JOIN core.topic t USING (topic_id) "
                            "WHERE t.slug = 'divinity' LIMIT 1").fetchone()
        update = StoryUpdate(story_id=sid, headline="h", summary="s", new_facts=[fact("will occur on April 22, 2027")],
                             sources=["gn:a"], category="oficial", novelty="new", importance="alta", confidence=0.9)
        day = date(2099, 1, 2)  # dia que nenhuma entrega real usa
        first = save_delivery(rw, "divinity", day, update, ARTICLES)
        two_facts = update.model_copy(update={"new_facts": [fact("will occur on April 22, 2027"),
                                                            fact("at PAX East in Boston")]})
        second = save_delivery(rw, "divinity", day, two_facts, ARTICLES)
        assert first == second
        timeline = topic_timeline(rw, "divinity", date(2099, 1, 3))
        assert [t for t in timeline if t["day"] == "2099-01-02"] == [
            {"day": "2099-01-02", "text": "x", "status": "confirmado"}] * 2  # os 2 fatos novos, não 3
        assert all(t["day"] != "2099-01-02" for t in topic_timeline(rw, "divinity", day))  # só dias anteriores
    finally:
        rw.rollback()
        rw.close()


def test_summary_check_flags_invented_number_unsignaled_rumor_and_missing_accents():
    from tracker.golden.summary_check import check
    facts = [{"text": "Lançamento em 12 de março de 2027", "quote": "launches March 12, 2027", "status": "confirmado"}]
    good = {"headline": "Lumen Saga chega em 12 de março", "summary": "O jogo será lançado em 12 de março de 2027."}
    assert check(good, facts) == []
    invented = {"headline": "Lumen Saga chega em 12 de março", "summary": "O jogo custará 70 dólares."}
    assert check(invented, facts)[0].startswith("número que não está nos fatos: 70")
    rumor = [{"text": "Modo cooperativo, segundo insider", "quote": "co-op mode", "status": "rumor"}]
    flat = {"headline": "Lumen Saga terá modo cooperativo", "summary": "O jogo terá modo cooperativo."}
    assert len(check(flat, rumor)) == 2
    hedged = {"headline": "Lumen Saga pode ter modo cooperativo", "summary": "Um insider afirma que o jogo terá cooperativo."}
    assert check(hedged, rumor) == []
    assert check({"headline": "Lumen Saga tera modo novo", "summary": "O jogo será lançado em 12 de março."}, facts) == ["sem acento: 'tera'"]


def test_fact_confidence_is_computed_from_status_and_official_source():
    from tracker.grounding import fact_confidence
    arts = [{"n": 1, "key": "a", "official": True}, {"n": 2, "key": "b", "official": False}]
    confirmed_official = NewFact(text="x", quote="y", source="1", status="confirmado")
    confirmed = NewFact(text="x", quote="y", source="2", status="confirmado")
    rumor = NewFact(text="x", quote="y", source="2", status="rumor")
    assert fact_confidence([confirmed_official, confirmed], arts) == 0.9
    assert fact_confidence([rumor], arts) == 0.4
    assert fact_confidence([confirmed], arts, ["fato 1: trecho não está"]) == 0.6
    assert fact_confidence([], arts) == 0.0
