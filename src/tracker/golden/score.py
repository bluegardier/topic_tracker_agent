"""Corretor do golden set do T1: mede um método de similaridade nos pares e nos blocos de dias agrupados.

Pares (`evals/t1/pares.toml`): precisão, recall e F1 de "mesma história" por limiar. O limiar é escolhido pelo F1
nos casos de desenvolvimento e só então aplicado ao holdout (regra 3 do BOAS_PRATICAS_GOLDEN_SET.md).
Blocos (`evals/t1/clusters.toml`): o método agrupa todos os artigos do período (agrupamento por líder) e o
resultado é comparado com o agrupamento humano por B-cubed e por pares do bloco (sem viés de sorteio).

Métodos: `lexical` (letras da manchete), `semantic` (cosseno dos embeddings) e `hybrid` (peso w entre os dois,
escolhido no dev junto com o limiar). `semantic`/`hybrid` precisam de `tracker.cli embed` antes.

Uso: uv run python -m tracker.golden.score [--method lexical|semantic|hybrid]
"""

import argparse
import tomllib
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from itertools import combinations
from pathlib import Path

import psycopg

from core.db.settings import DbSettings
from tracker.embed import cosine, gemini_embedder, load_vectors, synthetic_vectors
from tracker.golden.items import EVALS, Item, load_real, load_synthetic
from tracker.golden.lexical import title_similarity
from tracker.stories.cluster import leader_cluster

Similarity = Callable[[Item, Item], float]
METHODS = ("lexical", "semantic", "hybrid")
HYBRID_WEIGHTS = (0.25, 0.5, 0.75)  # peso da similaridade lexical


def lexical(a: Item, b: Item) -> float:
    return title_similarity(a.title, b.title)


def variants(method: str, vectors: dict[str, list[float]] | None = None) -> dict[str, Similarity]:
    """Variantes de um método; a melhor (com o limiar) é escolhida no dev."""
    if method == "lexical":
        return {"lexical": lexical}
    if vectors is None:
        raise ValueError(f"método {method} precisa de vetores")

    def semantic(a: Item, b: Item) -> float:
        return cosine(vectors[a.key], vectors[b.key])

    if method == "semantic":
        return {"semantic": semantic}
    return {f"hybrid w={w}": (lambda a, b, w=w: w * lexical(a, b) + (1 - w) * semantic(a, b)) for w in HYBRID_WEIGHTS}
THRESHOLDS = [round(0.05 * i, 2) for i in range(1, 20)]


@dataclass(frozen=True)
class Pair:
    id: str
    a: str
    b: str
    same_story: bool
    stratum: str
    topic: str
    holdout: bool
    tags: tuple[str, ...] = ()


@dataclass
class Block:
    id: str
    topic: str
    holdout: bool
    stories: dict[str, list[str]] = field(default_factory=dict)  # id da história -> chaves


def load_pairs(path: Path = EVALS / "pares.toml") -> list[Pair]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return [Pair(p["id"], p["a"], p["b"], p["same_story"], p["stratum"], p["topic"], p.get("holdout", False),
                 tuple(p.get("tags", []))) for p in data["pair"]]


def load_blocks(path: Path = EVALS / "clusters.toml") -> list[Block]:
    if not path.exists():
        return []
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return [Block(b["id"], b["topic"], b.get("holdout", False), {s["id"]: s["members"] for s in b["story"]})
            for b in data["block"]]


@dataclass
class PRF:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0

    def add(self, gold: bool, pred: bool) -> None:
        if gold and pred:
            self.tp += 1
        elif pred:
            self.fp += 1
        elif gold:
            self.fn += 1
        else:
            self.tn += 1

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    def row(self) -> str:
        return (f"P={self.precision:.2f} R={self.recall:.2f} F1={self.f1:.2f} "
                f"(tp={self.tp} fp={self.fp} fn={self.fn} tn={self.tn})")


def score_pairs(pairs: list[Pair], sims: dict[str, float], threshold: float) -> PRF:
    m = PRF()
    for p in pairs:
        m.add(p.same_story, sims[p.id] >= threshold)
    return m


def bcubed(gold: dict[str, str], pred: dict[str, str]) -> tuple[float, float, float]:
    """B-cubed: precisão e recall médios por artigo (gold/pred: chave -> id do grupo)."""
    gold_groups, pred_groups = defaultdict(set), defaultdict(set)
    for k, g in gold.items():
        gold_groups[g].add(k)
    for k, g in pred.items():
        pred_groups[g].add(k)
    ps, rs = [], []
    for k in gold:
        inter = len(gold_groups[gold[k]] & pred_groups[pred[k]])
        ps.append(inter / len(pred_groups[pred[k]]))
        rs.append(inter / len(gold_groups[gold[k]]))
    p, r = sum(ps) / len(ps), sum(rs) / len(rs)
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def evaluate(method: str, items: dict[str, Item], pairs: list[Pair], blocks: list[Block],
             sims_by_variant: dict[str, Similarity] | None = None) -> str:
    sims_by_variant = sims_by_variant or variants(method)
    missing = sorted({k for p in pairs for k in (p.a, p.b) if k not in items})
    if missing:
        raise LookupError(f"{len(missing)} chave(s) do golden set sem artigo no banco/sintéticos, ex.: {missing[:3]}")
    dev = [p for p in pairs if not p.holdout]
    hold = [p for p in pairs if p.holdout]

    out = [f"# T1: método `{method}` — {datetime.now():%Y-%m-%d %H:%M}",
           f"pares: {len(pairs)} ({sum(p.same_story for p in pairs)} positivos), dev {len(dev)}, holdout {len(hold)}", ""]
    # escolhe variante e limiar só no dev
    best = None
    for name, fn in sims_by_variant.items():
        sims_v = {p.id: fn(items[p.a], items[p.b]) for p in pairs}
        curve_v = [(t, score_pairs(dev, sims_v, t)) for t in THRESHOLDS]
        t_v, m_v = max(curve_v, key=lambda x: (x[1].f1, -x[0]))
        if len(sims_by_variant) > 1:
            out.append(f"variante {name}: melhor F1 no dev {m_v.f1:.2f} no limiar {t_v:.2f}")
        if best is None or m_v.f1 > best[3].f1:
            best = (name, fn, sims_v, m_v, t_v, curve_v)
    variant, sim, sims, best_m, best_t, curve = best
    out += ([""] if len(sims_by_variant) > 1 else []) + [f"## Curva no desenvolvimento ({variant})"]
    for t, m in curve:
        out.append(f"limiar {t:.2f}: {m.row()}")
    out += ["", f"## Limiar escolhido no dev: {best_t:.2f} ({best_m.row()})",
            f"holdout no mesmo limiar: {score_pairs(hold, sims, best_t).row()}", "", "## Por estrato (todos os pares, limiar escolhido)"]
    by_stratum = defaultdict(list)
    for p in pairs:
        by_stratum[p.stratum].append(p)
        for tag in p.tags:
            by_stratum[f"tag:{tag}"].append(p)
    for name in sorted(by_stratum):
        out.append(f"{name:22} n={len(by_stratum[name]):3}  {score_pairs(by_stratum[name], sims, best_t).row()}")

    if blocks:
        out += ["", "## Blocos agrupados inteiros (agrupamento por líder, limiar escolhido)"]
        for b in blocks:
            gold = {k: sid for sid, members in b.stories.items() for k in members}
            absent = [k for k in gold if k not in items]
            block_items = [items[k] for k in gold if k in items]
            pred = leader_cluster(block_items, sim, best_t, lambda x: x.published_at, lambda x: x.key)
            gold = {k: v for k, v in gold.items() if k in pred}
            p, r, f = bcubed(gold, pred)
            pm = PRF()
            for x, y in combinations(gold, 2):
                pm.add(gold[x] == gold[y], pred[x] == pred[y])
            out.append(f"{b.id} ({'holdout' if b.holdout else 'dev'}): {len(gold)} artigos, {len(b.stories)} histórias"
                       f" | B-cubed P={p:.2f} R={r:.2f} F1={f:.2f} | pares do bloco {pm.row()}"
                       + (f" | {len(absent)} chave(s) ausente(s)" if absent else ""))
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--method", choices=METHODS, default="lexical")
    args = parser.parse_args()
    synthetic = load_synthetic()
    pairs, blocks = load_pairs(), load_blocks()
    with psycopg.connect(DbSettings().conninfo("agent_ro")) as conn:
        items = load_real(conn)
        vectors = load_vectors(conn) if args.method != "lexical" else None
    items.update(synthetic)
    if vectors is not None:
        try:
            vectors.update(synthetic_vectors(list(synthetic.values()), None))
        except LookupError:
            vectors.update(synthetic_vectors(list(synthetic.values()), gemini_embedder()))
        needed = {k for p in pairs for k in (p.a, p.b)} | {k for b in blocks for m in b.stories.values() for k in m}
        missing = sorted(k for k in needed if k in items and k not in vectors)
        if missing:
            raise SystemExit(f"{len(missing)} artigo(s) do golden sem embedding: rode `uv run python -m tracker.cli embed`")
    report = evaluate(args.method, items, pairs, blocks, variants(args.method, vectors))
    out = Path("saida") / f"t1_golden_{args.method}_{datetime.now():%Y%m%d_%H%M%S}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(report + "\n", encoding="utf-8")
    print(report)
    print(f"\n(gravado em {out})")


if __name__ == "__main__":
    main()
