"""Novidade v4 (extrair por matéria e consolidar) com LLMs falsos: vereditos viram fatos e rótulo em código."""

import asyncio

from tests.test_graph import SPEC, TEXT, Fake, story
from tracker.novelty_v4 import extract, novelty_v4, to_novelty
from tracker.schemas import ArticleClaims, Claim, ClaimVerdict, Consolidation

GOOD = Claim(text="Divinity terá gameplay em 22 de abril de 2027 na PAX East.", quote="will occur on April 22, 2027",
             status="confirmado")
BAD = Claim(text="Divinity lança em março.", quote="launches in March", status="confirmado")


def cands(n: int) -> list[dict]:
    return [{"id": f"c{i}", "text": f"fato {i}", "quote": "q", "source": "1", "status": "confirmado"}
            for i in range(1, n + 1)]


def cons(*pairs) -> Consolidation:
    return Consolidation(reason="r", verdicts=[ClaimVerdict(id=i, verdict=v, duplicate_of=d) for i, v, d in pairs])


def test_label_comes_from_verdicts():
    out, w = to_novelty(cands(3), cons(("c1", "ja_entregue", None), ("c2", "muda_item", None), ("c3", "detalhe", None)))
    assert out.label == "update" and [f.text for f in out.new_facts] == ["fato 2"] and w == []
    out, _ = to_novelty(cands(2), cons(("c1", "muda_item", None), ("c2", "novo_acontecimento", None)))
    assert out.label == "new" and len(out.new_facts) == 2
    out, _ = to_novelty(cands(2), cons(("c1", "opiniao", None), ("c2", "ja_entregue", None)))
    assert out.label == "repeat" and out.new_facts == []


def test_duplicate_is_dropped_and_target_kept():
    out, w = to_novelty(cands(2), cons(("c1", "novo_acontecimento", None), ("C2", "duplicata", "c1")))
    assert [f.text for f in out.new_facts] == ["fato 1"] and w == []


def test_missing_verdict_or_duplicate_cycle_counts_as_new():
    out, w = to_novelty(cands(2), cons(("c1", "ja_entregue", None)))
    assert out.label == "new" and [f.text for f in out.new_facts] == ["fato 2"] and "c2: sem_veredito" in w[0]
    out, w = to_novelty(cands(2), cons(("c1", "duplicata", "c2"), ("c2", "duplicata", "c1")))
    assert len(out.new_facts) == 2 and len(w) == 2


def test_extract_numbers_candidates_and_drops_unproven():
    s = story()
    candidates, dropped = asyncio.run(extract(Fake(ArticleClaims(claims=[GOOD, BAD])), SPEC, s))
    assert dropped == 1 and candidates == [{"id": "c1", "text": GOOD.text, "quote": GOOD.quote, "source": "1",
                                            "status": "confirmado"}]
    assert GOOD.quote in TEXT


def test_novelty_v4_end_to_end_and_no_candidates_is_repeat():
    consolidate = Fake(cons(("c1", "novo_acontecimento", None)))
    out, info = asyncio.run(novelty_v4(Fake(ArticleClaims(claims=[GOOD])), consolidate, SPEC, story()))
    assert out.label == "new" and out.new_facts[0].source == "1" and info["candidates"] == 1
    consolidate = Fake(cons())
    out, info = asyncio.run(novelty_v4(Fake(ArticleClaims(claims=[BAD])), consolidate, SPEC, story()))
    assert out.label == "repeat" and consolidate.calls == 0 and info["dropped"] == 1
