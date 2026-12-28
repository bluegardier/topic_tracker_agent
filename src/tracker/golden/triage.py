"""Corretor da triagem do T2: relevância e categoria juntas, com o LLM de verdade.

Casos:
- artigos avulsos de `evals/t2/categorias.toml` (relevantes e fora do tópico; história de um artigo só);
- histórias do Divinity em `evals/t1/clusters.toml` (a história inteira é um caso, relevante ou não).
Fichas dos tópicos: `evals/t2/topic_specs.toml`.

Métricas:
- relevância: precisão e recall de "é do tópico", e as **notícias escondidas** (do tópico, marcadas como fora);
- categoria: as mesmas de `tracker.golden.categories`, só nos casos que o ouro diz serem do tópico (fora do tópico
  previsto conta como erro, com o rótulo `fora`);
- escondidas no total: do tópico e não-misc no ouro, mas fora ou misc na previsão (o pior erro).

Respostas ficam em cache (`data/golden/triage_cache/`, fora do git) por versão do prompt: rodar de novo não paga de
novo. O holdout só roda com `--split holdout` explícito: use uma vez, no fim.

Uso:
  uv run python -m tracker.golden.triage --split dev
"""

import argparse
import hashlib
import json
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg
from langchain_core.messages import HumanMessage, SystemMessage

from core.db.settings import DbSettings
from tracker.golden.categories import CATEGORIES, LABELS, evaluate, format_scores
from tracker.golden.items import EVALS, Item, load_real
from tracker.prompts import SYSTEM_PROMPT, TRIAGE_PROMPT, triage_inputs
from tracker.schemas import TopicSpec, Triage

SPECS = Path("evals/t2/topic_specs.toml")
CACHE = Path("data/golden/triage_cache")
OUTSIDE = "fora"


@dataclass(frozen=True)
class TriageCase:
    id: str
    topic: str
    articles: tuple[dict, ...]
    relevant: bool
    category: str | None
    holdout: bool
    notes: str


def load_specs(path: Path = SPECS) -> dict[str, TopicSpec]:
    return {t["slug"]: TopicSpec(**t) for t in tomllib.loads(path.read_text(encoding="utf-8"))["topic"]}


def _article(item: Item) -> dict:
    return {"key": item.key, "source": item.source_name, "language": item.language,
            "published_at": item.published_at.isoformat(), "title": item.title, "text": item.text}


def load_triage_cases(items: dict[str, Item], labels: Path = LABELS,
                      blocks: Path = EVALS / "clusters.toml") -> list[TriageCase]:
    cases = []
    for a in tomllib.loads(labels.read_text(encoding="utf-8")).get("article", []):
        cases.append(TriageCase(a["key"], a["topic"], (_article(items[a["key"]]),), a["relevant"],
                                a.get("category"), a["holdout"], a.get("notes", "")))
    for b in tomllib.loads(blocks.read_text(encoding="utf-8")).get("block", []):
        for s in b["story"]:
            arts = tuple(_article(items[k]) for k in s["members"] if k in items)
            if arts and "relevant" in s:
                cases.append(TriageCase(f"{b['id']}/{s['id']}", b["topic"], arts, s["relevant"],
                                        s.get("category"), b["holdout"], s.get("label", "")[:120]))
    return cases


def prompt_version() -> str:
    """Muda quando o prompt, o formato ou o modelo mudam: o cache antigo deixa de valer."""
    from tracker.graph import base_llm
    blob = SYSTEM_PROMPT + TRIAGE_PROMPT + json.dumps(Triage.model_json_schema(), sort_keys=True) + base_llm.model
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def run_one(spec: TopicSpec, case: TriageCase) -> dict:
    from tracker.graph import triage_llm
    messages = [SystemMessage(SYSTEM_PROMPT),
                HumanMessage(TRIAGE_PROMPT.format(**triage_inputs(spec, list(case.articles))))]
    try:
        t = triage_llm.invoke(messages)
        return {"id": case.id, "relevant": t.relevant, "category": t.category, "reason": t.reason}
    except Exception as e:  # erro de uma história não derruba a medição: entra no relatório
        return {"id": case.id, "error": f"{type(e).__name__}: {e}"[:300]}


def predict(cases: list[TriageCase], specs: dict[str, TopicSpec], workers: int = 4) -> dict[str, dict]:
    path = CACHE / f"{prompt_version()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if "error" not in row:
                done[row["id"]] = row
    todo = [c for c in cases if c.id not in done]
    with ThreadPoolExecutor(workers) as pool, path.open("a", encoding="utf-8") as f:
        for row in pool.map(lambda c: run_one(specs[c.topic], c), todo):
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            done[row["id"]] = row  # com erro também: aparece no relatório e é refeito na próxima rodada
    return done


def predicted_label(row: dict) -> str:
    if "error" in row:
        return "erro"
    return row["category"] if row["relevant"] and row["category"] in CATEGORIES else (
        OUTSIDE if not row["relevant"] else "sem_categoria")


def report(cases: list[TriageCase], preds: dict[str, dict], split: str) -> str:
    rows = [(c, preds[c.id]) for c in cases]
    errors = [c for c, p in rows if "error" in p]
    ok = [(c, p) for c, p in rows if "error" not in p]
    tp = sum(c.relevant and p["relevant"] for c, p in ok)
    fp = sum(not c.relevant and p["relevant"] for c, p in ok)
    fn = sum(c.relevant and not p["relevant"] for c, p in ok)
    tn = sum(not c.relevant and not p["relevant"] for c, p in ok)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    rel = [(c, p) for c, p in ok if c.relevant and c.category]
    cat = evaluate([c.category for c, _ in rel], [predicted_label(p) for _, p in rel])
    worth = [(c, p) for c, p in rel if c.category != "misc"]
    hidden = [(c, p) for c, p in worth if predicted_label(p) in (OUTSIDE, "misc")]
    lines = [
        f"# T2 triagem (LLM) — split {split} — prompt {prompt_version()} — {datetime.now():%Y-%m-%d %H:%M}",
        f"casos: {len(rows)} ({sum(c.relevant for c in cases)} do tópico); erros de chamada: {len(errors)}",
        "",
        f"## Relevância: precisão {prec:.2f}, recall {rec:.2f} (acertos {tp + tn}/{len(ok)})",
        f"do tópico marcadas como fora (escondidas): {fn}; fora do tópico marcadas como do tópico (ruído): {fp}",
        "",
        *format_scores("Categoria (só casos do tópico)", cat),
        f"(previsão fora do tópico dentro destes casos: {sum(predicted_label(p) == OUTSIDE for _, p in rel)})",
        "",
        f"## Notícias escondidas (ouro do tópico e não-misc; previsto fora ou misc): {len(hidden)}/{len(worth)} "
        f"= {len(hidden) / len(worth) if worth else 0:.2f}",
        "",
        "## Erros, um por um",
    ]
    for c, p in ok:
        gold = c.category if c.relevant else OUTSIDE
        pred = predicted_label(p)
        if gold != pred:
            lines.append(f"- [{c.topic}] {c.id[:40]} | ouro {gold} | previsto {pred}")
            lines.append(f"    manchete: {c.articles[0]['title'][:150]}" + (f" (+{len(c.articles) - 1})" if len(c.articles) > 1 else ""))
            lines.append(f"    LLM: {p['reason'][:200]}")
            if c.notes:
                lines.append(f"    nota do ouro: {c.notes[:150]}")
    for c in errors:
        lines.append(f"- ERRO {c.id[:40]}: {preds[c.id]['error']}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=["dev", "holdout"], default="dev")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with psycopg.connect(DbSettings().conninfo("agent_ro")) as conn:
        items = load_real(conn)
    cases = [c for c in load_triage_cases(items) if c.holdout == (args.split == "holdout")]
    preds = predict(cases, load_specs(), args.workers)
    text = report(cases, preds, args.split)
    out = Path("saida") / f"t2_triagem_{args.split}_{datetime.now():%Y%m%d_%H%M%S}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    print(text + f"\n(gravado em {out})")


if __name__ == "__main__":
    main()
