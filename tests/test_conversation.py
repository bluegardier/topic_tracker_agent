"""Grafo de conversa com LLM falso e respostas do usuário em sequência (Command(resume=...))."""

from pydantic import ValidationError

from tracker.conversation import MAX_TURNS, build_conversation_graph, run
from tracker.schemas import SearchQuery, TopicSpec

Q = [SearchQuery(edition="pt", term="Divinity Larian"), SearchQuery(edition="en", term="Divinity Larian")]
NO_EXCL = TopicSpec(slug="divinity", name="Divinity (novo RPG da Larian)", entities=["Divinity", "Larian Studios"],
                    interests=["gameplay"], queries=Q)
FULL = NO_EXCL.model_copy(update={"exclusions": ["Divinity: Original Sin 2"]})


class FakeLlm:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def invoke(self, messages):
        self.calls += 1
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return a


def converse(llm, replies, taken=frozenset()):
    saved, seen = [], []
    graph = build_conversation_graph(llm=llm, taken=lambda: set(taken), saver=lambda s, r: saved.append((s, r)))
    answers = list(replies)

    def reply(payload):
        seen.append(payload)
        return answers.pop(0)

    return run(graph, "quero acompanhar o novo Divinity", reply), saved, seen


def test_divinity_asks_exclusion_then_saves_only_after_yes():
    out, saved, seen = converse(FakeLlm(NO_EXCL, FULL), ["não inclua o Original Sin 2", "s"])
    assert [p["kind"] for p in seen] == ["question", "confirm"] and "exclusão" in seen[0]["text"]
    assert out["status"] == "saved" and saved == [(FULL, "quero acompanhar o novo Divinity")] and out["turns"] == 2


def test_cancel_saves_nothing():
    out, saved, _ = converse(FakeLlm(FULL), ["n"])
    assert out["status"] == "cancelled" and saved == []


def test_yes_with_correction_is_not_approval():
    out, saved, seen = converse(FakeLlm(FULL), ["sim, mas tira o BG3", "s"])
    assert [p["kind"] for p in seen] == ["confirm", "confirm"] and len(saved) == 1


def test_gives_up_after_max_turns_without_saving():
    out, saved, seen = converse(FakeLlm(FULL), ["talvez"] * 10)
    assert out["status"] == "gave_up" and saved == [] and len(seen) == MAX_TURNS


def test_invalid_spec_becomes_a_question_and_taken_slug_blocks():
    try:
        TopicSpec(slug="x", name="Jogos", entities=[])
    except ValidationError as e:
        err = e
    out, saved, seen = converse(FakeLlm(err, FULL), ["o novo Divinity, da Larian", "s"])
    assert "entities" in seen[0]["text"] and out["status"] == "saved"
    out, saved, seen = converse(FakeLlm(FULL), ["chame de divinity_novo"] * 10, taken={"divinity"})
    assert "já existe" in seen[0]["text"] and saved == []
