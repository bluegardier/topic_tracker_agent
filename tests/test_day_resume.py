"""T4: o grafo do dia retoma depois de uma queda sem refazer as histórias que já terminaram e sem duplicar entregas.

A queda é simulada por uma BaseException (como o processo morrendo): os nós só pegam Exception, então ela atravessa
o grafo e interrompe a rodada. Rodar de novo com o mesmo thread_id e input None retoma do checkpoint.
"""

import asyncio
import uuid
from collections import Counter
from datetime import date

import pytest
from langgraph.checkpoint.memory import MemorySaver

from core.db.settings import DbSettings
from tests.test_graph import SPEC, llms, story
from tracker.graph import build_day_graph, new_day_state
from tracker.schemas import Triage


class Crash(BaseException):
    """O processo caiu (kill -9, falta de luz)."""


def stories(n: int) -> list[dict]:
    out = [story(i) for i in range(1, n + 1)]
    for s in out:
        s["articles"][0]["title"] = f"Divinity notícia {s['story_id']}"
    return out


class SlowCrashTriage:
    """Triagem falsa que conta chamadas por história. A história `crash_on` demora e derruba o processo: quando ela
    cai, as outras já terminaram (é o caso que interessa: o que estava pronto não pode ser refeito)."""

    def __init__(self, crash_on: int):
        self.crash_on, self.crash, self.calls = crash_on, True, Counter()

    async def ainvoke(self, messages):
        sid = next(i for i in range(1, 10) if f"Divinity notícia {i}" in messages[-1].content)
        self.calls[sid] += 1
        if sid == self.crash_on and self.crash:
            await asyncio.sleep(0.3)
            raise Crash()
        return Triage(relevant=True, category="oficial", reason="r")


async def run_twice(saver, thread_id: str, n: int = 4, crash_on: int = 3):
    triage = SlowCrashTriage(crash_on)
    calls = triage.calls
    graph = build_day_graph(llms(triage=triage), loader=lambda spec, day, config: stories(n),
                            checkpointer=saver)
    config = {"configurable": {"thread_id": thread_id}}
    with pytest.raises(Crash):
        await graph.ainvoke(new_day_state(SPEC, date(2026, 12, 14)), config)
    first = Counter(calls)
    pending = (await graph.aget_state(config)).next
    triage.crash = False
    state = await graph.ainvoke(None, config)  # retoma
    second = calls - first
    return first, second, pending, state


def check(first, second, pending, state, n=4, crash_on=3):
    assert pending  # a rodada parou no meio: há passo pendente no checkpoint
    done_before = {sid for sid in first if sid != crash_on}
    assert not done_before & set(second)  # história que já tinha terminado não chama o LLM de novo
    assert crash_on in second  # a que caiu é refeita
    assert len(state["updates"]) == n  # cada história entregue uma vez só (sem duplicar pelo reducer)
    assert sorted(u.story_id for u in state["updates"]) == list(range(1, n + 1))


def test_resume_after_crash_memory_saver():
    check(*asyncio.run(run_twice(MemorySaver(), "t")))


def test_resume_after_crash_postgres_saver():
    from tracker.checkpointer import async_postgres_checkpointer

    try:
        settings = DbSettings()
        settings.conninfo("agent_rw")
    except ValueError as exc:
        pytest.skip(f"Postgres indisponível: {exc}")
    thread_id = f"test:{uuid.uuid4()}"

    async def go():
        async with async_postgres_checkpointer(settings) as saver:
            try:
                return await run_twice(saver, thread_id)
            finally:
                await saver.adelete_thread(thread_id)

    check(*asyncio.run(go()))


def test_story_failure_is_structured_for_run_error():
    from tests.test_graph import Fake

    def triage(messages):
        raise RuntimeError("falha de rede")

    graph = build_day_graph(llms(triage=Fake(triage)), loader=lambda spec, day, config: stories(1))
    state = asyncio.run(graph.ainvoke(new_day_state(SPEC, date(2026, 12, 14))))
    (failure,) = state["failures"]
    assert failure["story_id"] == 1 and failure["kind"] == "unknown" and "falha de rede" in failure["message"]
