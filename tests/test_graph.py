"""Caminhos dos grafos do T2 com LLMs falsos (sem rede): cada saída para "ocultar", o crítico e o fan-out do dia."""

import asyncio
from datetime import date

from tracker.graph import Llms, build_day_graph, build_story_graph, new_day_state, new_story_state, render_digest
from tracker.schemas import Critique, NewFact, Novelty, Summary, TopicSpec, Triage

SPEC = TopicSpec(slug="divinity", name="Divinity", entities=["Divinity"], exclusions=["Original Sin 2"], interests=[])
TEXT = "The Divinity gameplay reveal will occur on April 22, 2027, at PAX East in Boston."


def story(story_id: int = 1) -> dict:
    return {"story_id": story_id, "topic": "divinity", "day": "2026-12-14", "n_articles": 1, "timeline": [],
            "articles": [{"n": 1, "key": f"gn:{story_id}", "article_id": None, "source": "PC Gamer", "language": "en",
                          "published_at": "2026-12-14T08:00:00", "official": False,
                          "title": "Divinity gameplay at PAX East", "text": TEXT}]}


class Fake:
    """LLM falso: devolve as respostas em ordem (ou chama uma função) e conta as chamadas."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    async def ainvoke(self, messages):
        self.calls += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer(messages) if callable(answer) else answer


GOOD_FACT = NewFact(text="Gameplay em 22 de abril de 2027 na PAX East.", quote="will occur on April 22, 2027",
                    source="1", status="confirmado")
BAD_FACT = NewFact(text="Lança em 1 de março.", quote="launches on March 1, 2027", source="1", status="confirmado")
GOOD_SUMMARY = Summary(headline="Divinity terá gameplay na PAX East em 22 de abril",
                       summary="A Larian mostrará o gameplay de Divinity em 22 de abril de 2027, na PAX East.",
                       importance="alta")


def llms(triage=None, novelty=None, summary=None, critic=None) -> Llms:
    return Llms(triage=triage or Fake(Triage(relevant=True, category="oficial", reason="r")),
                novelty=novelty or Fake(Novelty(new_facts=[GOOD_FACT], label="new", reason="r")),
                summary=summary or Fake(GOOD_SUMMARY),
                critic=critic or Fake(Critique(approved=True)))


def run_story(l: Llms, critic: bool = True) -> dict:
    return asyncio.run(build_story_graph(l, critic).ainvoke(new_story_state(SPEC, story())))


def test_off_topic_misc_and_repeat_are_hidden_without_more_calls():
    l = llms(triage=Fake(Triage(relevant=False, category=None, reason="r")))
    assert run_story(l)["hidden_reason"] == "fora_do_topico" and l.novelty.calls == 0
    l = llms(triage=Fake(Triage(relevant=True, category="misc", reason="r")))
    assert run_story(l)["hidden_reason"] == "misc" and l.novelty.calls == 0
    l = llms(novelty=Fake(Novelty(new_facts=[], label="repeat", reason="r")))
    assert run_story(l)["hidden_reason"] == "repeat" and l.summary.calls == 0


def test_new_story_is_delivered_with_keys_and_computed_confidence():
    out = run_story(llms())
    d = out["draft"]
    assert out["hidden_reason"] is None and d.novelty == "new" and d.category == "oficial"
    assert d.sources == ["gn:1"] and d.new_facts[0].source == "gn:1" and d.confidence == 0.8


def test_unproven_facts_are_dropped_and_all_unproven_hides():
    out = run_story(llms(novelty=Fake(Novelty(new_facts=[GOOD_FACT, BAD_FACT], label="new", reason="r"))))
    assert [f.text for f in out["draft"].new_facts] == [GOOD_FACT.text] and len(out["grounding_errors"]) == 1
    assert out["draft"].confidence == 0.6  # 0,8 menos 0,2 pelo fato descartado
    out = run_story(llms(novelty=Fake(Novelty(new_facts=[BAD_FACT], label="new", reason="r"))))
    assert out["hidden_reason"] == "reprovado"


def test_critic_rejection_triggers_rewrite_then_approval():
    critic = Fake(Critique(approved=False, problems=["exagero na manchete"]), Critique(approved=True))
    summary = Fake(GOOD_SUMMARY)
    out = run_story(llms(summary=summary, critic=critic))
    assert summary.calls == 2 and critic.calls == 2 and out["rounds"] == 2 and out["critique"].approved


def test_revision_sees_previous_draft_and_problems():
    seen = []

    def capture(messages):
        seen.append(messages)
        return GOOD_SUMMARY

    critic = Fake(Critique(approved=False, problems=["rumor como fato"]), Critique(approved=True))
    run_story(llms(summary=Fake(capture), critic=critic))
    assert len(seen[0]) == 2 and len(seen[1]) == 4 and "rumor como fato" in seen[1][-1].content


def test_code_rules_reject_before_llm_critic_and_fallback_after_limit():
    invented = Summary(headline="Divinity terá gameplay em 22 de abril", summary="Custará 70 dólares.", importance="alta")
    critic = Fake(Critique(approved=True))
    out = run_story(llms(summary=Fake(invented), critic=critic))
    assert critic.calls == 0  # as regras em código reprovaram as duas vezes: o crítico LLM nem foi chamado
    assert out["rounds"] == 2 and out["draft"].summary == GOOD_FACT.text  # resumo seguro: o texto do fato


def test_no_critic_mode_skips_llm_critic():
    critic = Fake(Critique(approved=False, problems=["x"]))
    out = run_story(llms(critic=critic), critic=False)
    assert critic.calls == 0 and out["critique"].approved


def test_day_graph_fans_out_collects_and_isolates_errors():
    def triage(messages):
        prompt = messages[-1].content
        if "ganha multiplayer" in prompt:  # (a ficha cita "Original Sin 2" em todo prompt)
            return Triage(relevant=False, category=None, reason="r")
        if "boom" in prompt:
            raise RuntimeError("falha de rede")
        return Triage(relevant=True, category="oficial", reason="r")

    stories = [story(1), story(2), story(3)]
    stories[1]["articles"][0]["title"] = "Original Sin 2 ganha multiplayer"
    stories[2]["articles"][0]["title"] = "boom"
    graph = build_day_graph(llms(triage=Fake(triage)), loader=lambda spec, day, config: stories)
    state = asyncio.run(graph.ainvoke(new_day_state(SPEC, date(2026, 12, 14))))
    assert len(state["updates"]) == 1 and sorted(state["hidden"]) == ["erro", "fora_do_topico"]
    assert len(state["errors"]) == 1 and "falha de rede" in state["errors"][0]
    digest = render_digest(state)
    assert "1 notícia(s); 2 oculta(s)" in digest and "Fontes: PC Gamer" in digest


def test_day_graph_with_no_stories():
    graph = build_day_graph(llms(), loader=lambda spec, day, config: [])
    state = asyncio.run(graph.ainvoke(new_day_state(SPEC, date(2026, 12, 14))))
    assert state["updates"] == [] and state["hidden"] == []
