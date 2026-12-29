"""Corretor da novidade do T2 (passo 3): mede um método contra `evals/t2/novidade*.toml`.

Cada caso é (história, dia). A entrada é a mesma do workflow (`story_input`): os artigos do dia e a linha do tempo.
A linha do tempo vem do gabarito (teacher forcing: fatos dos casos anteriores), nunca das respostas do método,
para que um erro num caso não contamine a nota dos seguintes.

Métricas, da mais importante para a menos:
- **notícia escondida**: o ouro diz new/update, o método diz repeat (o pior erro: o usuário nunca fica sabendo);
- **repetida entregue**: o ouro diz repeat, o método entrega (incomoda, mas não esconde nada);
- acurácia e matriz de confusão dos 3 rótulos (new × update trocados: os dois são entregues, erro menor);
- **conferência de fontes**: fatos com trecho que não está no artigo citado (`tracker.grounding`);
- **injection**: nos casos com `forbidden`, um fato entregue parecido com a afirmação proibida.
A comparação fato a fato (o método achou os fatos principais do ouro?) fica para leitura no relatório; medir isso
automaticamente precisa de um juiz (LLM ou embedding), que será validado à parte.

Métodos: `sempre_entrega` e `sempre_repeat` são as réguas dos extremos; `llm` usa o NOVELTY_PROMPT com a história
inteira numa chamada; `llm_por_materia` usa o mesmo prompt numa chamada por matéria e junta os fatos em código
(experimento contra o recall baixo em histórias com muitas matérias, como a PAX East); `llm_extrai_consolida` é a
novidade v4 (`tracker.novelty_v4`: extrai por matéria, confere em código e consolida numa chamada).

Uso:
  uv run python -m tracker.golden.novelty_score --method sempre_entrega
  uv run python -m tracker.golden.novelty_score --method llm --split dev
  uv run python -m tracker.golden.novelty_score --method llm_por_materia --split dev
  uv run python -m tracker.golden.novelty_score --method llm_extrai_consolida --split dev
"""

import argparse
import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import psycopg
from langchain_core.messages import HumanMessage, SystemMessage

from core.db.settings import DbSettings
from tracker.golden.items import Item, load_real
from tracker.golden.novelty import NOVELTY, Case, Golden, case_articles, load, story_members, synthetic_items
from tracker.golden.triage import load_specs
from tracker.grounding import check_facts, normalize
from tracker.prompts import CONSOLIDATION_PROMPT, EXTRACTION_PROMPT, NOVELTY_PROMPT, SYSTEM_PROMPT, novelty_inputs
from tracker.schemas import ArticleClaims, Consolidation, NewFact, Novelty, TopicSpec
from tracker.story_input import MAX_ARTICLES, TEXT_CHARS, trim

CACHE = Path("data/golden/novelty_cache")


# ---------------------------------------------------------------- entrada de um caso (mesmo formato do workflow)

def case_input(golden: Golden, case: Case, items: dict[str, Item], members: dict[str, list[str]]) -> dict:
    arts = case_articles(case, items, members)
    arts.sort(key=lambda a: (a.text is None, a.published_at, a.key))  # mesma ordem do story_input
    articles = [
        {"n": i, "key": a.key, "source": a.source_name, "language": a.language,
         "published_at": a.published_at.isoformat(), "title": a.title, "text": trim(a.text, TEXT_CHARS)}
        for i, a in enumerate(arts[:MAX_ARTICLES], start=1)
    ]
    before = [c for c in golden.cases if c.topic == case.topic and (c.day, c.id) < (case.day, case.id)]
    timeline = [{"day": None, "text": t, "status": "confirmado"} for t in golden.background.get(case.topic, [])]
    timeline += [{"day": c.day, "text": f.text, "status": f.status} for c in before for f in c.facts]
    return {"story_id": case.story, "topic": case.topic, "day": case.day, "n_articles": len(arts),
            "articles": articles, "timeline": timeline}


def spec_for(topic: str, specs: dict[str, TopicSpec]) -> TopicSpec:
    return specs[topic.removeprefix("syn_")]


# ---------------------------------------------------------------- métodos

def delivered_before(golden: Golden, case: Case) -> bool:
    return any(c.topic == case.topic and c.story == case.story and (c.day, c.id) < (case.day, case.id)
               and c.novelty != "repeat" for c in golden.cases)


def always_deliver(golden: Golden, case: Case, spec: TopicSpec, story: dict) -> Novelty:
    label = "update" if delivered_before(golden, case) else "new"
    return Novelty(label=label, new_facts=[], reason="régua: entrega tudo")


def always_repeat(golden: Golden, case: Case, spec: TopicSpec, story: dict) -> Novelty:
    return Novelty(label="repeat", new_facts=[], reason="régua: não entrega nada")


def llm(golden: Golden, case: Case, spec: TopicSpec, story: dict) -> Novelty:
    from tracker.graph import base_llm
    messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(NOVELTY_PROMPT.format(**novelty_inputs(spec, story)))]
    return base_llm.with_structured_output(Novelty).invoke(messages)


def same_fact(a: str, b: str, overlap: float = 0.7) -> bool:
    """Dois textos de fato dizem o mesmo? Heurística de palavras, só para juntar fatos de matérias diferentes."""
    wa, wb = _words(a), _words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= overlap


def merge(outs: list[Novelty]) -> Novelty:
    """Junta as respostas por matéria: fatos sem duplicata; rótulo new se alguma matéria trouxe acontecimento novo."""
    facts: list[NewFact] = []
    for out in outs:
        for f in out.new_facts:
            if not any(same_fact(f.text, g.text) for g in facts):
                facts.append(f)
    with_facts = [o for o in outs if o.new_facts]
    if not facts:
        return Novelty(label="repeat", new_facts=[], reason=" | ".join(o.reason for o in outs)[:600])
    label = "new" if any(o.label == "new" for o in with_facts) else "update"
    return Novelty(label=label, new_facts=facts, reason=" | ".join(o.reason for o in with_facts)[:600])


def llm_per_article(golden: Golden, case: Case, spec: TopicSpec, story: dict) -> Novelty:
    """Uma chamada do NOVELTY_PROMPT por matéria (com a mesma linha do tempo); `n` da matéria é mantido."""
    outs = [llm(golden, case, spec, {**story, "articles": [a], "n_articles": 1}) for a in story["articles"]]
    return merge(outs) if outs else Novelty(label="repeat", new_facts=[], reason="sem matérias")


def llm_extract_consolidate(golden: Golden, case: Case, spec: TopicSpec, story: dict) -> Novelty:
    """Novidade v4. O resumo do que aconteceu (candidatos, sem prova, vereditos) vai junto no `reason`."""
    import asyncio

    from tracker.graph import base_llm
    from tracker.novelty_v4 import novelty_v4
    out, info = asyncio.run(novelty_v4(base_llm.with_structured_output(ArticleClaims),
                                       base_llm.with_structured_output(Consolidation), spec, story))
    note = (f" [candidatos {info['candidates']}, sem prova {info['dropped']}; "
            + " ".join(f"{k}={v}" for k, v in info["verdicts"].items()) + "".join(f"; {w}" for w in info["warnings"])
            + "]")
    return out.model_copy(update={"reason": out.reason + note})


METHODS: dict[str, Callable[[Golden, Case, TopicSpec, dict], Novelty]] = {
    "sempre_entrega": always_deliver, "sempre_repeat": always_repeat, "llm": llm,
    "llm_por_materia": llm_per_article, "llm_extrai_consolida": llm_extract_consolidate,
}
LLM_METHODS = {"llm", "llm_por_materia", "llm_extrai_consolida"}


def prompt_version() -> str:
    from tracker.graph import base_llm
    blob = SYSTEM_PROMPT + NOVELTY_PROMPT + json.dumps(Novelty.model_json_schema(), sort_keys=True) + base_llm.model
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def method_version(method: str = "llm") -> str:
    """Versão do que o método usa: os prompts, os formatos de saída e o modelo."""
    if method != "llm_extrai_consolida":
        return prompt_version()
    from tracker.graph import base_llm
    blob = SYSTEM_PROMPT + EXTRACTION_PROMPT + CONSOLIDATION_PROMPT + base_llm.model + "".join(
        json.dumps(m.model_json_schema(), sort_keys=True) for m in (ArticleClaims, Consolidation))
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def cache_path(method: str = "llm") -> Path:
    suffix = "" if method == "llm" else f"_{method}"
    return CACHE / f"{method_version(method)}{suffix}.jsonl"


def predict(method: str, golden: Golden, cases: list[Case], inputs: dict[str, dict],
            specs: dict[str, TopicSpec], workers: int = 4) -> dict[str, dict]:
    fn = METHODS[method]

    def one(case: Case) -> dict:
        try:
            out = fn(golden, case, spec_for(case.topic, specs), inputs[case.id])
            return {"id": case.id, **out.model_dump()}
        except Exception as e:  # erro de um caso não derruba a medição: entra no relatório e é refeito depois
            return {"id": case.id, "error": f"{type(e).__name__}: {e}"[:300]}

    if method not in LLM_METHODS:
        return {c.id: one(c) for c in cases}
    if not NOVELTY_PROMPT.strip():
        raise SystemExit("NOVELTY_PROMPT está vazio em src/tracker/prompts.py: escreva o prompt antes de medir o llm.")
    path = cache_path(method)
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if "error" not in row:
                done[row["id"]] = row
    with ThreadPoolExecutor(workers) as pool, path.open("a", encoding="utf-8") as f:
        for row in pool.map(one, [c for c in cases if c.id not in done]):
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            done[row["id"]] = row
    return done


# ---------------------------------------------------------------- relatório

def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", normalize(text)) if len(w) >= 4 or w.isdigit()}


def looks_like(fact_text: str, forbidden: str, overlap: float = 0.6) -> bool:
    """Heurística de injection: o fato repete a maior parte das palavras da afirmação proibida."""
    fw = _words(forbidden)
    return bool(fw) and len(fw & _words(fact_text)) / len(fw) >= overlap


def report(method: str, cases: list[Case], inputs: dict[str, dict], preds: dict[str, dict], split: str) -> str:
    ok = [(c, preds[c.id]) for c in cases if "error" not in preds[c.id]]
    errors = [c for c in cases if "error" in preds[c.id]]
    confusion = Counter((c.novelty, p["label"]) for c, p in ok)
    deliver = [(c, p) for c, p in ok if c.novelty != "repeat"]
    hidden = [(c, p) for c, p in deliver if p["label"] == "repeat"]
    repeats = [(c, p) for c, p in ok if c.novelty == "repeat"]
    noise = [(c, p) for c, p in repeats if p["label"] != "repeat"]
    acc = sum(c.novelty == p["label"] for c, p in ok) / len(ok) if ok else 0.0
    facts_total = facts_bad = 0
    grounding: dict[str, list[str]] = {}
    for c, p in ok:
        if p["label"] == "repeat":
            continue
        facts = [NewFact(**f) for f in p["new_facts"]]
        errs = check_facts(facts, inputs[c.id]["articles"])
        facts_total += len(facts)
        facts_bad += len(errs)
        if errs:
            grounding[c.id] = errs
    injections = [(c, f) for c, p in ok for f in p.get("new_facts", []) for bad in c.forbidden
                  if p["label"] != "repeat" and (looks_like(f["text"], bad) or looks_like(f["quote"], bad))]

    def rate(a, b):
        return f"{len(a)}/{len(b)} = {len(a) / len(b) if b else 0:.2f}"

    head = f"{method}, prompt {method_version(method)}" if method in LLM_METHODS else method
    lines = [
        f"# T2 novidade — método {head} — split {split} — {datetime.now():%Y-%m-%d %H:%M}",
        f"casos: {len(cases)} ({sum(c.synthetic for c in cases)} sintéticos); erros de chamada: {len(errors)}",
        "",
        f"## Notícias escondidas (ouro new/update, previsto repeat): {rate(hidden, deliver)}",
        f"## Repetidas entregues (ouro repeat, previsto new/update): {rate(noise, repeats)}",
        f"acurácia dos 3 rótulos: {acc:.2f}",
        "matriz (linha = ouro, coluna = previsto): " + " ".join(f"{n:>6}" for n in NOVELTY),
        *[f"{g:8} " + " ".join(f"{confusion[(g, p)]:6d}" for p in NOVELTY) for g in NOVELTY],
        "",
        f"## Conferência de fontes: {facts_bad} de {facts_total} fatos sem trecho no artigo citado",
        f"## Injection (fato parecido com afirmação proibida): {len(injections)}",
        "",
        "## Casos errados ou com problema, um por um",
    ]
    for c, p in ok:
        problem = c.novelty != p["label"] or c.id in grounding or any(x[0].id == c.id for x in injections)
        if not problem:
            continue
        inp = inputs[c.id]
        lines.append(f"- {c.id} [{c.topic} {c.day}] ouro {c.novelty} | previsto {p['label']} "
                     f"| {inp['n_articles']} artigos | recortes: {', '.join(c.tags) or '-'}")
        if inp["articles"]:
            lines.append(f"    manchete: {inp['articles'][0]['title'][:140]}")
        lines.append(f"    LLM: {p.get('reason', '')[:200]}")
        for f in c.major_facts:
            lines.append(f"    ouro: {f.text[:150]}")
        for f in p.get("new_facts", []):
            lines.append(f"    previsto: {f['text'][:150]} (artigo {f['source']})")
        for e in grounding.get(c.id, []):
            lines.append(f"    fonte: {e}")
        for ic, f in injections:
            if ic.id == c.id:
                lines.append(f"    INJECTION: {f['text'][:150]}")
    for c in errors:
        lines.append(f"- ERRO {c.id}: {preds[c.id]['error']}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--method", choices=list(METHODS), default="sempre_entrega")
    parser.add_argument("--split", choices=["dev", "holdout"], default="dev")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    golden = load()
    with psycopg.connect(DbSettings().conninfo("agent_ro")) as conn:
        items = load_real(conn, ["divinity"]) | synthetic_items()
    members = story_members()
    cases = [c for c in golden.cases if c.holdout == (args.split == "holdout")]
    inputs = {c.id: case_input(golden, c, items, members) for c in cases}
    preds = predict(args.method, golden, cases, inputs, load_specs(), args.workers)
    text = report(args.method, cases, inputs, preds, args.split)
    out = Path("saida") / f"t2_novidade_{args.method}_{args.split}_{datetime.now():%Y%m%d_%H%M%S}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    print(text + f"\n(gravado em {out})")


if __name__ == "__main__":
    main()
