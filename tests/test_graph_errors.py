"""Tratamento de erros dos nós (tracker.node_errors) com LLMs falsos: cada tipo de erro tem a sua reação, e nenhum
esconde uma história em silêncio."""

import asyncio
from datetime import date

import pytest
from langchain_core.exceptions import ModelAuthenticationError, ModelRateLimitError, OutputParserException

from tests.test_graph import GOOD_SUMMARY, SPEC, Fake, llms, story
from tracker.graph import build_day_graph, build_story_graph, new_day_state, new_story_state, render_digest
from tracker.node_errors import PermanentError, classify, retry_policy
from tracker.schemas import Critique, Triage

NO_WAIT = retry_policy(initial_interval=0)


def run_story(l, s=None) -> dict:
    return asyncio.run(build_story_graph(l, retry=NO_WAIT).ainvoke(new_story_state(SPEC, s or story())))


def run_day(l, stories, config=None) -> dict:
    graph = build_day_graph(l, loader=lambda spec, day, cfg: stories, retry=NO_WAIT)
    return asyncio.run(graph.ainvoke(new_day_state(SPEC, date(2026, 12, 14)), config or {}))


def rate_limit():
    return ModelRateLimitError("429 quota")


def test_classify():
    assert classify(rate_limit()) == "transient"
    assert classify(OutputParserException("x")) == "malformed"
    assert classify(ModelAuthenticationError("401")) == "permanent"
    assert classify(KeyError("topic")) == "permanent"
    assert classify(RuntimeError("?")) == "unknown"


def test_transient_once_then_ok_is_delivered():
    l = llms(triage=Fake(rate_limit(), Triage(relevant=True, category="oficial", reason="r")))
    out = run_story(l)
    assert out["draft"] is not None and l.triage.calls == 2 and out["warnings"] == []


def test_transient_always_becomes_visible_error_and_day_goes_on():
    def triage(messages):
        if "story-2" in messages[-1].content:
            raise rate_limit()
        return Triage(relevant=True, category="oficial", reason="r")

    two = story(2)
    two["articles"][0]["title"] = "story-2 Divinity"
    state = run_day(llms(triage=Fake(triage)), [story(1), two])
    assert len(state["updates"]) == 1 and state["hidden"] == ["erro"]
    assert "ModelRateLimitError" in state["errors"][0]
    assert "com erro" in render_digest(state)


def test_malformed_once_retries_with_the_error_shown():
    seen = []

    def ok(messages):
        seen.append(messages)
        return Triage(relevant=True, category="oficial", reason="r")

    l = llms(triage=Fake(OutputParserException("json quebrado"), ok))
    out = run_story(l)
    assert out["draft"] is not None and out["warnings"] == []
    assert "fora do formato" in seen[0][-1].content and "json quebrado" in seen[0][-1].content


def test_malformed_triage_twice_is_shown_as_on_topic():
    out = run_story(llms(triage=Fake(None)))
    assert out["draft"].category == "oficial" and "triagem malformada" in out["warnings"][0]


def test_malformed_novelty_twice_delivers_raw_headlines():
    l = llms(novelty=Fake(None))
    out = run_story(l)
    d = out["draft"]
    assert not d.verified and d.new_facts == [] and d.confidence == 0 and d.importance == "baixa"
    assert "Divinity gameplay at PAX East" in d.summary and l.summary.calls == 0
    assert "novidade malformada" in out["warnings"][0]


def test_malformed_summary_twice_uses_fact_texts_without_critic():
    l = llms(summary=Fake(OutputParserException("x")))
    out = run_story(l)
    assert out["draft"].summary.startswith("Gameplay em 22 de abril") and l.critic.calls == 0
    assert "resumo malformado" in out["warnings"][0]


def test_malformed_critic_twice_approves_by_rules():
    l = llms(critic=Fake(None))
    out = run_story(l)
    assert out["critique"].approved and out["draft"].headline == GOOD_SUMMARY.headline
    assert "crítico malformado" in out["warnings"][0]


def test_story_without_data_is_hidden_without_llm_calls():
    l = llms()
    empty = story()
    empty["articles"] = []
    assert run_story(l, empty)["hidden_reason"] == "sem_dados" and l.triage.calls == 0


class RecordingConn:
    def __init__(self):
        self.used = False

    def __getattr__(self, name):
        self.used = True
        raise AssertionError("save_day não devia rodar")


@pytest.mark.parametrize("error", [ModelAuthenticationError("401 chave inválida"), KeyError("topic_nme")])
def test_permanent_error_stops_the_day_and_saves_nothing(error):
    conn = RecordingConn()
    with pytest.raises(PermanentError):
        run_day(llms(triage=Fake(error)), [story(1), story(2)], {"configurable": {"save": True, "conn_rw": conn}})
    assert not conn.used


def test_day_digest_shows_warnings_and_unverified_tag():
    state = run_day(llms(novelty=Fake(None)), [story(1)])
    text = render_digest(state)
    assert "sem verificação" in text and "Avisos:" in text and "história 1: novidade malformada" in text


def test_critic_rejection_still_works_with_retry_policy():
    critic = Fake(Critique(approved=False, problems=["exagero"]), Critique(approved=True))
    out = run_story(llms(critic=critic))
    assert out["rounds"] == 2 and out["critique"].approved
