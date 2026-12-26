"""Revisão de pares perto do limiar (T1): gera um arquivo para marcar "mesma história?" e junta o que foi marcado
ao golden set.

Os pares mais úteis para rotular são os que o método atual quase decide errado: os que ficam perto do limiar.
`make` sorteia pares novos (fora de pares.toml) em faixas da similaridade do método em produção (hybrid-v1);
`merge` copia os pares marcados para `evals/t1/pares.toml` (stratum = revisao, holdout 20% com semente fixa),
sem manchetes (elas ficam só no arquivo de revisão, fora do git).

Uso:
  uv run python -m tracker.golden.review make [--topic apex] [--per-band 5]
  # editar data/golden/t1_revisao.toml: same_story = "s" ou "n" (deixe "" para pular); notes opcional
  uv run python -m tracker.golden.review merge
"""

import argparse
import random
import tomllib
from pathlib import Path

import psycopg

from core.db.settings import DbSettings
from tracker.embed import load_vectors
from tracker.golden.items import EVALS, load_real
from tracker.golden.sample import _q, candidate_pairs
from tracker.golden.score import load_pairs
from tracker.stories.assign import DEFAULT_METHOD, METHODS, Article, similarity

REVIEW = Path("data/golden/t1_revisao.toml")
SEED = 20261227


def bands(threshold: float) -> list[tuple[str, float, float]]:
    """Faixas em volta do limiar: logo abaixo (o método separa), logo acima (o método junta) e acima."""
    return [("abaixo", threshold - 0.10, threshold), ("acima", threshold, threshold + 0.10),
            ("bem_acima", threshold + 0.10, threshold + 0.25)]


def make(topics: list[str] | None, per_band: int, method: str = DEFAULT_METHOD, path: Path = REVIEW) -> int:
    m = METHODS[method]
    with psycopg.connect(DbSettings().conninfo("agent_ro")) as conn:
        items = {i.key: i for i in load_real(conn, topics).values()}
        vectors = load_vectors(conn, m.model, m.input_kind)
    done = {frozenset((p.a, p.b)) for p in load_pairs()}
    arts = {k: Article(0, i.title, i.published_at, vectors[k]) for k, i in items.items() if k in vectors}
    pools: dict[tuple[str, str], list] = {}
    for _, a, b in candidate_pairs(i for i in items.values() if i.key in arts):
        if frozenset((a.key, b.key)) in done:
            continue
        s = similarity(m, arts[a.key], arts[b.key])
        for name, lo, hi in bands(m.threshold):
            if lo <= s < hi:
                pools.setdefault((a.topic, name), []).append((s, a, b))
    rng = random.Random(SEED)
    lines = [f"# Revisão de pares ({method}, limiar {m.threshold}). Marque same_story = \"s\" ou \"n\";",
             "# deixe \"\" para pular. Depois: uv run python -m tracker.golden.review merge", ""]
    n = 0
    for (topic, band), pool in sorted(pools.items()):
        for s, a, b in rng.sample(pool, min(per_band, len(pool))):
            n += 1
            lines += ["[[pair]]", f'id = "r{n:03d}"', f'topic = "{topic}"', f'band = "{band}"', f"similarity = {s:.3f}",
                      f"a = {_q(a.key)}", f"b = {_q(b.key)}", f"a_title = {_q(a.title)}", f"b_title = {_q(b.title)}",
                      f"a_meta = {_q(f'{a.language} {a.published_at:%Y-%m-%d %H:%M} {a.source_name}')}",
                      f"b_meta = {_q(f'{b.language} {b.published_at:%Y-%m-%d %H:%M} {b.source_name}')}",
                      'same_story = ""', 'notes = ""', ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return n


def merge(path: Path = REVIEW, pares: Path = EVALS / "pares.toml") -> int:
    reviewed = tomllib.loads(path.read_text(encoding="utf-8")).get("pair", [])
    existing = load_pairs(pares)
    done = {frozenset((p.a, p.b)) for p in existing}
    ids = {p.id for p in existing}
    marked = [p for p in reviewed if p["same_story"] in ("s", "n") and frozenset((p["a"], p["b"])) not in done]
    rng = random.Random(SEED)
    lines = ["", f"# Revisão perto do limiar ({path.name}), juntada pelo review merge.", ""]
    for p in marked:
        pid = p["id"]
        while pid in ids:
            pid = "r" + pid
        ids.add(pid)
        lang_a, lang_b = p["a_meta"].split()[0], p["b_meta"].split()[0]
        lines += ["[[pair]]", f'id = "{pid}"', f'topic = "{p["topic"]}"', 'stratum = "revisao"', f"a = {_q(p['a'])}",
                  f"b = {_q(p['b'])}", f"same_story = {'true' if p['same_story'] == 's' else 'false'}",
                  f"holdout = {'true' if rng.random() < 0.2 else 'false'}",
                  f"tags = {'[\"cross_lang\"]' if lang_a != lang_b else '[]'}", f"notes = {_q(p.get('notes', ''))}", ""]
    if marked:
        with pares.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines))
    return len(marked)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("make")
    p.add_argument("--topic", action="append")
    p.add_argument("--per-band", type=int, default=5)
    sub.add_parser("merge")
    args = parser.parse_args()
    if args.cmd == "make":
        print(f"{make(args.topic, args.per_band)} pares em {REVIEW}")
    else:
        print(f"{merge()} pares juntados a {EVALS / 'pares.toml'}")


if __name__ == "__main__":
    main()
