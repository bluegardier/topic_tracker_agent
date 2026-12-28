"""Verificador do resumo do T2 (passo 4): roda o SUMMARY_PROMPT em cima das saídas reais da novidade e confere
regras em código. Não há gabarito de resumo: o relatório traz todos os resumos para leitura.

Entrada de cada caso: os fatos novos que a novidade (prompt congelado, do cache) encontrou nos casos que ela
entregou, a categoria do gabarito (casos reais) e a ficha do tópico. É o caminho real do workflow.

Regras conferidas:
- **número inventado**: todo número da manchete e do resumo aparece nos fatos (texto ou trecho);
- **rumor como fato**: com fato rumor, o texto sinaliza ("rumor", "pode", "segundo", "insider", "especula"...);
- **tamanho**: manchete até 110 caracteres; resumo até 3 frases e 450 caracteres;
- **idioma**: o texto está em português, com acentos;
- **opinião**: sem exclamação nem adjetivo de opinião ("incrível", "promissor"...).

Uso:
  uv run python -m tracker.golden.novelty_score --method llm --split dev   # antes: gera o cache da novidade
  uv run python -m tracker.golden.summary_check --split dev
"""

import argparse
import hashlib
import json
import re
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from tracker.golden.novelty import CLUSTERS, load
from tracker.golden.novelty_score import CACHE as NOVELTY_CACHE
from tracker.golden.novelty_score import prompt_version as novelty_version
from tracker.golden.novelty_score import spec_for
from tracker.golden.triage import load_specs
from tracker.grounding import normalize
from tracker.prompts import SUMMARY_PROMPT, SYSTEM_PROMPT, summary_inputs
from tracker.schemas import Summary

CACHE = Path("data/golden/summary_cache")
HEADLINE_MAX = 110
SUMMARY_MAX = 450
HEDGES = re.compile(r"\b(rumor\w*|boato\w*|pode|podem|poderia|possível|possivelmente|suposto|supostamente|segundo|"
                    r"insider|vazamento|vazad\w*|especula\w*|fãs|teoria|indício\w*|dataminer\w*|sem confirma\w*|"
                    r"não (foi |foram |está |é )?confirmad\w*|ainda não)\b", re.I)
OPINION = re.compile(r"!|\b(incrível|incríveis|ótim\w*|imperdível|promissor\w*|empolgante|decepcionante|"
                     r"fantástic\w*|espetacular)\b", re.I)
PT = re.compile(r"\b(de|que|o|a|os|as|e|do|da|em|um|uma|para|com|não)\b", re.I)
# Palavras comuns que, sem acento, denunciam texto sem acentuação ("sera", "tera", "nao").
NO_ACCENT = re.compile(r"\b(sera|serao|tera|terao|nao|serie|series|estreara|lancara|retornara|tambem|ja|apos|ate|so|voce)\b", re.I)
EN = re.compile(r"\b(the|and|of|to|is|in|will|with|for|that)\b", re.I)


def prompt_version() -> str:
    from tracker.graph import base_llm
    blob = SYSTEM_PROMPT + SUMMARY_PROMPT + json.dumps(Summary.model_json_schema(), sort_keys=True) + base_llm.model
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def story_categories(clusters: Path = CLUSTERS) -> dict[str, str]:
    out = {}
    for b in tomllib.loads(clusters.read_text(encoding="utf-8"))["block"]:
        for s in b["story"]:
            if s.get("category"):
                out[s["id"]] = s["category"]
    return out


def numbers(text: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+", text)}


def sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s])


def check(summary: dict, facts: list[dict]) -> list[str]:
    """Problemas de um resumo. Lista vazia = passou em todas as regras."""
    text = f"{summary['headline']}\n{summary['summary']}"
    problems = []
    allowed = numbers(" ".join(f"{f['text']} {f['quote']}" for f in facts))
    extra = numbers(text) - allowed
    if extra:
        problems.append(f"número que não está nos fatos: {', '.join(sorted(extra))}")
    rumors = [f for f in facts if f["status"] == "rumor"]
    if rumors and not HEDGES.search(summary["summary"]):
        problems.append("tem fato rumor, mas o resumo não sinaliza")
    if rumors and len(rumors) == len(facts) and not HEDGES.search(summary["headline"]):
        problems.append("só há rumores, mas a manchete não sinaliza")
    if len(summary["headline"]) > HEADLINE_MAX:
        problems.append(f"manchete com {len(summary['headline'])} caracteres (máx. {HEADLINE_MAX})")
    if sentences(summary["summary"]) > 3 or len(summary["summary"]) > SUMMARY_MAX:
        problems.append(f"resumo longo: {sentences(summary['summary'])} frases, {len(summary['summary'])} caracteres")
    if len(EN.findall(normalize(text))) > len(PT.findall(normalize(text))):
        problems.append("parece estar em inglês")
    if NO_ACCENT.search(text):
        problems.append(f"sem acento: {NO_ACCENT.search(text).group()!r}")
    if OPINION.search(text):
        problems.append(f"opinião ou exclamação: {OPINION.search(text).group()!r}")
    return problems


def delivered_cases(split: str) -> list[tuple]:
    """(caso, saída da novidade) dos casos que a novidade entregou, lidos do cache do prompt congelado."""
    path = NOVELTY_CACHE / f"{novelty_version()}.jsonl"
    if not path.exists():
        raise SystemExit(f"sem cache da novidade em {path}: rode antes o novelty_score --method llm")
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if "error" not in row:
            rows[row["id"]] = row
    golden = load()
    return [(c, rows[c.id]) for c in golden.cases
            if c.holdout == (split == "holdout") and c.id in rows and rows[c.id]["label"] != "repeat"]


def run(cases: list[tuple], workers: int = 4) -> dict[str, dict]:
    from tracker.graph import base_llm
    llm = base_llm.with_structured_output(Summary)
    specs, cats = load_specs(), story_categories()

    def one(item) -> dict:
        case, nov = item
        messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(SUMMARY_PROMPT.format(**summary_inputs(
            spec_for(case.topic, specs), nov["label"], nov["new_facts"], cats.get(case.story))))]
        try:
            return {"id": case.id, **llm.invoke(messages).model_dump()}
        except Exception as e:
            return {"id": case.id, "error": f"{type(e).__name__}: {e}"[:300]}

    path = CACHE / f"{prompt_version()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if "error" not in row:
                done[row["id"]] = row
    with ThreadPoolExecutor(workers) as pool, path.open("a", encoding="utf-8") as f:
        for row in pool.map(one, [x for x in cases if x[0].id not in done]):
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            done[row["id"]] = row
    return done


def report(cases: list[tuple], out: dict[str, dict], split: str) -> str:
    ok = [(c, n, out[c.id]) for c, n in cases if "error" not in out[c.id]]
    flagged = {c.id: check(s, n["new_facts"]) for c, n, s in ok}
    kinds = Counter(p.split(":")[0] for ps in flagged.values() for p in ps)
    lines = [
        f"# T2 resumo — prompt {prompt_version()} (novidade {novelty_version()}) — split {split} — "
        f"{datetime.now():%Y-%m-%d %H:%M}",
        f"resumos: {len(ok)}; com algum problema: {sum(bool(p) for p in flagged.values())}; "
        f"erros de chamada: {len(cases) - len(ok)}",
        "problemas: " + (", ".join(f"{k} {v}" for k, v in kinds.most_common()) or "nenhum"),
        "importância: " + ", ".join(f"{k} {v}" for k, v in Counter(s["importance"] for _, _, s in ok).most_common()),
        "",
        "## Todos os resumos (para ler)",
    ]
    for c, n, s in ok:
        mark = " <- " + "; ".join(flagged[c.id]) if flagged[c.id] else ""
        lines.append(f"- {c.id} [{n['label']}, {s['importance']}]{mark}")
        lines.append(f"    {s['headline']}")
        lines.append(f"    {s['summary']}")
        for f in n["new_facts"]:
            lines.append(f"      fato ({f['status']}): {f['text'][:140]}")
    for c, _ in cases:
        if "error" in out[c.id]:
            lines.append(f"- ERRO {c.id}: {out[c.id]['error']}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=["dev", "holdout"], default="dev")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    cases = delivered_cases(args.split)
    text = report(cases, run(cases, args.workers), args.split)
    path = Path("saida") / f"t2_resumo_{args.split}_{datetime.now():%Y%m%d_%H%M%S}.txt"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    print(text + f"\n(gravado em {path})")


if __name__ == "__main__":
    main()
