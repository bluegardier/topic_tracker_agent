"""Novidade v4: extrair os fatos matéria por matéria e consolidar numa chamada (experimento de 2026-12-29).

Por que: a v3 lê a história inteira numa chamada e, com muitas matérias, lista poucos fatos (recall baixo na PAX
East). Uma chamada por matéria acha tudo, mas cada uma decide "é novo?" sozinha: sai o mesmo fato várias vezes e
detalhe velho vira novidade. Aqui as duas tarefas ficam separadas:

1. extrair (uma chamada por matéria, sem a linha do tempo): todos os fatos com trecho;
2. conferir (código): o candidato cujo trecho não está na matéria sai antes de chegar ao LLM;
3. consolidar (uma chamada): um veredito por candidato (novo, muda, já entregue, detalhe, opinião, duplicata);
4. montar (código): fatos = candidatos novos ou que mudam algo; o rótulo sai dos vereditos.

Exemplo: PAX East com 8 matérias: c1 "demo em 22/4" (matéria 1) e c5 "gameplay reveal April 22" (matéria 4) viram
c1 novo_acontecimento + c5 duplicata de c1. Um fato só, com o trecho da matéria 1, rótulo new.
"""

import asyncio
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from tracker.grounding import fact_problem
from tracker.node_errors import ask_structured
from tracker.prompts import (
    CONSOLIDATION_PROMPT,
    EXTRACTION_PROMPT,
    SYSTEM_PROMPT,
    consolidation_inputs,
    extraction_inputs,
)
from tracker.schemas import Consolidation, NewFact, Novelty, TopicSpec

DELIVER = {"novo_acontecimento", "muda_item"}


async def extract(llm: Any, spec: TopicSpec, story: dict, concurrency: int = 4) -> tuple[list[dict], int]:
    """Candidatos com prova, numerados c1..cN na ordem das matérias, e quantos saíram por não ter prova."""
    gate = asyncio.Semaphore(concurrency)

    async def one(article: dict):
        prompt = EXTRACTION_PROMPT.format(**extraction_inputs(spec, article))
        async with gate:
            return await ask_structured(llm, [SystemMessage(SYSTEM_PROMPT), HumanMessage(prompt)])

    outs = await asyncio.gather(*(one(a) for a in story["articles"]))
    candidates, dropped = [], 0
    for article, out in zip(story["articles"], outs):
        for claim in out.claims:
            fact = NewFact(text=claim.text, quote=claim.quote, source=str(article["n"]), status=claim.status)
            if fact_problem(fact, story["articles"]):
                dropped += 1
                continue
            candidates.append({"id": f"c{len(candidates) + 1}", **fact.model_dump()})
    return candidates, dropped


def to_novelty(candidates: list[dict], consolidation: Consolidation) -> tuple[Novelty, list[str]]:
    """Monta a Novelty a partir dos vereditos. Candidato sem veredito, ou duplicata que não leva a nenhum
    candidato julgado, conta como novo (na dúvida, entregar) e gera um aviso."""
    by_id = {c["id"]: c for c in candidates}
    verdicts = {v.id.strip().lower(): v for v in consolidation.verdicts if v.id.strip().lower() in by_id}
    warnings = []

    def final(cid: str) -> str:
        v = verdicts.get(cid)
        if v is None:
            return "sem_veredito"
        if v.verdict != "duplicata":
            return v.verdict
        seen, cur = {cid}, v
        while cur is not None and cur.verdict == "duplicata":  # segue a cadeia até quem fica
            target = (cur.duplicate_of or "").strip().lower()
            if target not in by_id or target in seen:  # alvo inexistente ou ciclo (c1 -> c3 -> c1)
                return "duplicata_solta"
            seen.add(target)
            cur = verdicts.get(target)
        return "duplicata"  # sai; quem fica é o alvo, com o veredito dele

    facts, kinds = [], []
    for c in candidates:
        kind = final(c["id"])
        if kind in ("sem_veredito", "duplicata_solta"):
            warnings.append(f"{c['id']}: {kind}, tratado como novo")
            kind = "novo_acontecimento"
        if kind in DELIVER:
            facts.append(NewFact(text=c["text"], quote=c["quote"], source=c["source"], status=c["status"]))
            kinds.append(kind)
    label = "new" if "novo_acontecimento" in kinds else "update" if kinds else "repeat"
    return Novelty(new_facts=facts, label=label, reason=consolidation.reason), warnings


async def novelty_v4(extract_llm: Any, consolidate_llm: Any, spec: TopicSpec, story: dict,
                     concurrency: int = 4) -> tuple[Novelty, dict]:
    """A novidade v4 inteira. Devolve a Novelty e um resumo do que aconteceu (para o relatório e o log)."""
    candidates, dropped = await extract(extract_llm, spec, story, concurrency)
    info = {"candidates": len(candidates), "dropped": dropped, "warnings": [], "verdicts": {}}
    if not candidates:
        return Novelty(new_facts=[], label="repeat", reason="nenhum fato com prova nas matérias"), info
    prompt = CONSOLIDATION_PROMPT.format(**consolidation_inputs(spec, story, candidates))
    consolidation = await ask_structured(consolidate_llm, [SystemMessage(SYSTEM_PROMPT), HumanMessage(prompt)])
    novelty, warnings = to_novelty(candidates, consolidation)
    info["warnings"] = warnings
    info["verdicts"] = {v.id: v.verdict + (f">{v.duplicate_of}" if v.duplicate_of else "")
                        for v in consolidation.verdicts}
    return novelty, info
