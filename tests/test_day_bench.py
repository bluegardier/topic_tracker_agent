"""Banco de medição do crítico: o par com × sem crítico sai de uma rodada só (LLMs falsos)."""

import asyncio

from tests.test_graph import GOOD_SUMMARY, SPEC, Fake, llms, story
from tracker.golden.day_bench import run_story
from tracker.schemas import Critique, Summary

SECOND = Summary(headline="Larian mostrará Divinity na PAX East em 22 de abril",
                 summary="A Larian mostrará o gameplay de Divinity em 22 de abril de 2027, na PAX East.",
                 importance="alta")


def test_rejection_pairs_first_draft_with_final_text_and_counts_critic_cost():
    critic = Fake(Critique(approved=False, problems=["exagero"]), Critique(approved=True))
    base = llms(summary=Fake(GOOD_SUMMARY, SECOND), critic=critic)
    r = asyncio.run(run_story(SPEC, story(), base, asyncio.Semaphore(1)))
    assert r["without"]["headline"] == GOOD_SUMMARY.headline and r["with"]["headline"] == SECOND.headline
    assert r["rejections"][0]["problems"] == ["exagero"] and r["critic_calls"] == 3  # 2 críticas + 1 reescrita
    assert r["calls"]["critic"] == 2 and not r["fallback"]
