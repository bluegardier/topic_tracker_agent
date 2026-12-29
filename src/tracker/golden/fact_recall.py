"""Recall de fatos da novidade (T2): dos fatos principais do gabarito, quantos o método extraiu?

Por que existe: a rodada em série do Divinity (docs/agente/novidade.md) mostrou que um fato que falta hoje volta
amanhã como "atualização" (repetida entregue) ou nunca chega (escondida). O corretor da novidade media o rótulo e a
prova de cada fato, mas não quantos fatos principais foram pegos.

Como mede: um juiz LLM casa cada fato do gabarito (principal e secundário) com um fato previsto, ou com nenhum.
- **recall dos principais** = principais casados / principais do gabarito, nos casos que o ouro entrega;
- **fatos fora do gabarito** = previstos que não casaram com nenhum fato do ouro (podem ser bons ou inventados;
  ficam listados para leitura).

O juiz também é medido (`--check-judge`): com os próprios fatos do ouro como "previsão" ele precisa dar 100%;
com os fatos de outro caso, perto de 0%. Juiz que falha nisso não serve de régua.

Uso:
  uv run python -m tracker.golden.fact_recall --split dev
  uv run python -m tracker.golden.fact_recall --check-judge
"""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from tracker.golden.novelty import Case, Fact, load
from tracker.golden.novelty_score import LLM_METHODS, cache_path
from tracker.golden.novelty_score import prompt_version as novelty_version

CACHE = Path("data/golden/recall_cache")

JUDGE_PROMPT = """\
Tarefa: conferir quais fatos de um gabarito aparecem numa lista de fatos extraídos de notícias.

Para cada fato do gabarito (G1, G2, ...), diga qual fato extraído (P1, P2, ...) traz a mesma informação, ou null se
nenhum traz.

Regras:
- Mesma informação = o mesmo acontecimento, número, data, nome ou afirmação central, em qualquer idioma ou com outras
  palavras. Detalhes a mais ou a menos não importam; a informação central, sim.
- Um fato extraído pode cobrir vários fatos do gabarito (quando junta duas informações numa frase).
- Parecido não basta: "a demo será na PAX East" NÃO cobre "a demo terá 90 minutos".
- Rumor e confirmado contam como a mesma informação aqui (o status é medido em outro lugar).
- Responda um item para cada fato do gabarito, na ordem, com uma justificativa curta em português.

Fatos do gabarito:
{gold}

Fatos extraídos:
{predicted}
"""


class FactMatch(BaseModel):
    gold: str = Field(description='Número do fato do gabarito, como "G1".')
    predicted: str | None = Field(description='Número do fato extraído que traz a mesma informação ("P2"), ou null.')
    reason: str = Field(description="Uma frase curta.")


class Matches(BaseModel):
    matches: list[FactMatch]


def judge_version() -> str:
    from tracker.graph import base_llm
    blob = JUDGE_PROMPT + json.dumps(Matches.model_json_schema(), sort_keys=True) + base_llm.model
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def judge_inputs(gold: list[Fact], predicted: list[str]) -> str:
    g = "\n".join(f"G{i}. {f.text}" for i, f in enumerate(gold, start=1))
    p = "\n".join(f"P{i}. {t}" for i, t in enumerate(predicted, start=1)) or "(nenhum)"
    return JUDGE_PROMPT.format(gold=g, predicted=p)


def parse_matches(out: Matches, n_gold: int, n_predicted: int) -> tuple[dict[int, int | None], list[str]]:
    """Resposta do juiz -> {índice do ouro: índice previsto ou None}. Resposta fora do formato vira None + aviso
    (não derruba a medição, mas aparece no relatório: juiz que erra o formato com frequência precisa de revisão)."""
    result: dict[int, int | None] = dict.fromkeys(range(1, n_gold + 1))
    warnings = []
    for m in out.matches:
        try:
            g = int(m.gold.strip().upper().removeprefix("G"))
        except ValueError:
            warnings.append(f"juiz: número do ouro inválido {m.gold!r}")
            continue
        if g not in result:
            warnings.append(f"juiz: fato do ouro inexistente {m.gold!r}")
            continue
        if m.predicted in (None, "", "null"):
            continue
        try:
            p = int(m.predicted.strip().upper().removeprefix("P"))
        except ValueError:
            warnings.append(f"juiz: número previsto inválido {m.predicted!r}")
            continue
        if not 1 <= p <= n_predicted:
            warnings.append(f"juiz: fato previsto inexistente {m.predicted!r}")
            continue
        result[g] = p
    answered = {m.gold.strip().upper() for m in out.matches}
    if len(answered) < n_gold:
        warnings.append(f"juiz: respondeu {len(answered)} de {n_gold} fatos do ouro")
    return result, warnings


def judge(gold: list[Fact], predicted: list[str], llm=None) -> tuple[dict[int, int | None], list[str]]:
    if not gold:
        return {}, []
    if not predicted:
        return dict.fromkeys(range(1, len(gold) + 1)), []
    if llm is None:
        from tracker.graph import base_llm
        llm = base_llm.with_structured_output(Matches)
    out = llm.invoke([SystemMessage("Você confere fatos com cuidado e responde só no formato pedido."),
                      HumanMessage(judge_inputs(gold, predicted))])
    return parse_matches(out, len(gold), len(predicted))


def run(pairs: list[tuple[str, list[Fact], list[str]]], workers: int = 4) -> dict[str, dict]:
    """pairs: (chave, fatos do ouro, textos previstos). Cache por versão do juiz + chave + conteúdo."""
    path = CACHE / f"{judge_version()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done[row["key"]] = row

    def key(k, gold, pred):
        return k + ":" + hashlib.sha256(json.dumps([[f.text for f in gold], pred]).encode()).hexdigest()[:10]

    def one(item):
        k, gold, pred = item
        try:
            m, w = judge(gold, pred)
            return {"key": key(k, gold, pred), "matches": {str(g): p for g, p in m.items()}, "warnings": w}
        except Exception as e:
            return {"key": key(k, gold, pred), "error": f"{type(e).__name__}: {e}"[:300]}

    todo = [p for p in pairs if key(*p) not in done or "error" in done[key(*p)]]
    with ThreadPoolExecutor(workers) as pool, path.open("a", encoding="utf-8") as f:
        for row in pool.map(one, todo):
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            done[row["key"]] = row
    return {p[0]: done[key(*p)] for p in pairs}


# ---------------------------------------------------------------- medição

def novelty_rows(method: str = "llm") -> dict[str, dict]:
    path = cache_path(method)
    if not path.exists():
        raise SystemExit(f"sem cache da novidade em {path}: rode antes o novelty_score --method {method}")
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if "error" not in row:
            rows[row["id"]] = row
    return rows


def recall_report(cases: list[Case], rows: dict[str, dict], split: str, method: str = "llm") -> str:
    deliver = [c for c in cases if c.novelty != "repeat" and c.major_facts and c.id in rows]
    pairs = [(c.id, list(c.facts), [f["text"] for f in rows[c.id]["new_facts"]]) for c in deliver]
    results = run(pairs)
    total = hit = 0
    lines_cases, outside_total, warnings = [], 0, []
    for c in deliver:
        r, pred = results[c.id], rows[c.id]["new_facts"]
        if "error" in r:
            warnings.append(f"{c.id}: {r['error']}")
            continue
        warnings += [f"{c.id}: {w}" for w in r["warnings"]]
        matched = {int(g): p for g, p in r["matches"].items()}
        majors = [(i, f) for i, f in enumerate(c.facts, start=1) if f.major]
        got = [i for i, _ in majors if matched.get(i)]
        used = {p for p in matched.values() if p}
        outside = [f["text"] for j, f in enumerate(pred, start=1) if j not in used]
        total, hit, outside_total = total + len(majors), hit + len(got), outside_total + len(outside)
        lines_cases.append(f"- {c.id} [{c.day}, ouro {c.novelty}, previsto {rows[c.id]['label']}] "
                           f"principais {len(got)}/{len(majors)}; previstos {len(pred)}; fora do gabarito {len(outside)}")
        lines_cases += [f"    faltou: {f.text[:140]}" for i, f in majors if not matched.get(i)]
        lines_cases += [f"    fora do gabarito: {t[:140]}" for t in outside]
    lines = [
        f"# T2 recall de fatos — novidade {method} {novelty_version()}, juiz {judge_version()} — split {split} — "
        f"{datetime.now():%Y-%m-%d %H:%M}",
        f"casos que o ouro entrega, com fatos principais: {len(deliver)}",
        "",
        f"## Recall dos fatos principais: {hit}/{total} = {hit / total if total else 0:.2f}",
        f"## Fatos previstos fora do gabarito: {outside_total}",
        "",
        "## Por caso",
        *lines_cases,
    ]
    if warnings:
        lines += ["", "## Avisos do juiz", *[f"- {w}" for w in warnings]]
    return "\n".join(lines)


def check_judge(cases: list[Case]) -> str:
    """Régua do juiz: ouro contra ele mesmo (embaralhado) deve dar 100%; contra outro caso, perto de 0%."""
    with_facts = [c for c in cases if len(c.facts) >= 2]
    pairs = [(f"self:{c.id}", list(c.facts), [f.text for f in reversed(c.facts)]) for c in with_facts]
    pairs += [(f"other:{c.id}", list(c.facts), [f.text for f in with_facts[(i + 1) % len(with_facts)].facts])
              for i, c in enumerate(with_facts)]
    results = run(pairs)

    def rate(prefix):
        hit = tot = 0
        for k, gold, _ in pairs:
            if k.startswith(prefix) and "error" not in results[k]:
                tot += len(gold)
                hit += sum(1 for p in results[k]["matches"].values() if p)
        return f"{hit}/{tot} = {hit / tot if tot else 0:.2f}"

    return "\n".join([f"# Régua do juiz {judge_version()} — {len(with_facts)} casos com 2+ fatos",
                      f"ouro contra ele mesmo (esperado 1,00): {rate('self:')}",
                      f"ouro contra outro caso (esperado perto de 0): {rate('other:')}"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=["dev", "holdout"], default="dev")
    parser.add_argument("--check-judge", action="store_true")
    parser.add_argument("--method", choices=sorted(LLM_METHODS), default="llm")
    args = parser.parse_args()
    golden = load()
    if args.check_judge:
        text, name = check_judge([c for c in golden.cases if not c.holdout]), "t2_recall_juiz"
    else:
        cases = [c for c in golden.cases if c.holdout == (args.split == "holdout")]
        text = recall_report(cases, novelty_rows(args.method), args.split, args.method)
        name = f"t2_recall_{args.method}_{args.split}"
    out = Path("saida") / f"{name}_{datetime.now():%Y%m%d_%H%M%S}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    print(text + f"\n(gravado em {out})")


if __name__ == "__main__":
    main()
