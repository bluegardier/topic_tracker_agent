"""Ficha do tópico: formato (Pydantic), completude (gaps), aprovação e banco; e o juiz do recall de fatos."""

import psycopg
import pytest
from pydantic import ValidationError

from core.db.settings import DbSettings
from tracker.golden.fact_recall import FactMatch, Matches, judge, parse_matches
from tracker.golden.novelty import Fact
from tracker.schemas import SearchQuery, TopicSpec
from tracker.topic_spec import (
    IncompleteSpec,
    NotApproved,
    gaps,
    load_spec,
    save_spec,
    validation_problems,
)

BASE = {"slug": "lumen_saga", "name": "Lumen Saga (RPG da Aurora Games)", "entities": ["Lumen Saga", "Aurora Games"]}
QUERIES = [SearchQuery(edition="pt", term="Lumen Saga"), SearchQuery(edition="en", term="Lumen Saga")]


def problems(**kw) -> list[str]:
    with pytest.raises(ValidationError) as e:
        TopicSpec(**(BASE | kw))
    return validation_problems(e.value)


def test_pydantic_rejects_empty_or_contradictory_specs():
    assert any(p.startswith("entities") for p in problems(entities=[]))
    assert any(p.startswith("entities") or "entities" in p for p in problems(entities=["  ", ""]))
    assert any(p.startswith("slug") for p in problems(slug="Lumen Saga!"))
    assert any("entities e em exclusions" in p for p in problems(exclusions=["lumen saga"]))
    assert any("nunca traria nada" in p for p in problems(queries=QUERIES, exclude_terms=["Saga"]))
    assert any("after:" in p for p in problems(queries=[{"edition": "pt", "term": "Lumen after:2026-01-01"}]))
    assert any(p.startswith("queries.0.edition") for p in problems(queries=[{"edition": "ja", "term": "ルーメン"}]))


def test_pydantic_cleans_lists_and_dedupes_queries():
    spec = TopicSpec(**BASE | {"interests": [" gameplay ", "Gameplay", "", "data  de lançamento"],
                               "queries": QUERIES + [SearchQuery(edition="pt", term="lumen saga")]})
    assert spec.interests == ["gameplay", "data de lançamento"]
    assert [(q.edition, q.term) for q in spec.queries] == [("pt", "lumen saga"), ("en", "Lumen Saga")]


def test_gaps_separate_blocking_from_questions():
    draft = TopicSpec(**BASE)  # rascunho válido: ainda sem buscas
    assert [(g.field, g.blocking) for g in gaps(draft)] == [("queries", True), ("exclusions", False),
                                                            ("interests", False)]
    only_en = TopicSpec(**BASE, queries=[QUERIES[1]], exclusions=["Lumen Saga 1"], interests=["data"])
    assert [(g.field, g.blocking) for g in gaps(only_en)] == [("queries", False)]  # falta pt: pergunta
    full = TopicSpec(**BASE, queries=QUERIES, exclusions=["Lumen Saga 1"], interests=["data"])
    assert gaps(full) == [] and gaps(full, {"lumen_saga"})[0].blocking


def test_save_requires_explicit_approval_and_completeness():
    spec = TopicSpec(**BASE)
    with pytest.raises(NotApproved):
        save_spec(None, spec, approved=False)
    with pytest.raises(NotApproved):
        save_spec(None, spec, approved="sim")  # só True conta; texto do LLM não é aprovação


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


def test_spec_round_trips_through_the_database(ingestor):
    with pytest.raises(IncompleteSpec):
        save_spec(ingestor, TopicSpec(**BASE), approved=True)  # sem buscas
    spec = TopicSpec(**BASE, queries=QUERIES, exclusions=["Lumen Saga 1 (2019)"], interests=["data"])
    save_spec(ingestor, spec, approved=True, request="quero acompanhar o Lumen Saga")
    loaded = load_spec(ingestor, "lumen_saga")  # o banco devolve as buscas em ordem de edição
    assert loaded.model_copy(update={"queries": []}) == spec.model_copy(update={"queries": []})
    assert sorted(loaded.queries, key=str) == sorted(spec.queries, key=str)
    with pytest.raises(IncompleteSpec):
        save_spec(ingestor, spec, approved=True)  # slug já existe e replace=False
    ingestor.execute("INSERT INTO core.topic (slug, name) VALUES ('sem_ficha', 'x')")
    with pytest.raises(LookupError, match="ficha aprovada"):
        load_spec(ingestor, "sem_ficha")


def test_recall_judge_parsing_survives_bad_answers():
    out = Matches(matches=[FactMatch(gold="G1", predicted="P2", reason=""),
                           FactMatch(gold="G2", predicted="P9", reason=""),
                           FactMatch(gold="X", predicted=None, reason="")])
    matched, warnings = parse_matches(out, n_gold=3, n_predicted=2)
    assert matched == {1: 2, 2: None, 3: None}
    assert any("P9" in w for w in warnings) and any("2 de 3" in w or "inválido" in w for w in warnings)


def test_recall_judge_skips_llm_when_trivial():
    class Boom:
        def invoke(self, _):
            raise AssertionError("não devia chamar o LLM")

    gold = [Fact("f1", "Demo em 22/4", True, "confirmado", ())]
    assert judge(gold, [], llm=Boom()) == ({1: None}, [])
    assert judge([], ["x"], llm=Boom()) == ({}, [])
