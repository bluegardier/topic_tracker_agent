"""Sorteio dos pares candidatos do golden set do T1 (manual em docs/dedup/golden_pares.md).

Pares possíveis = artigos do mesmo tópico publicados com até 3 dias de diferença. Quase todos são histórias
diferentes (no The Traitors, 84% têm similaridade de manchete quase zero), então um sorteio uniforme quase não
traria positivos. Por isso o sorteio é por **estrato**:

- `alta` (>= 0,50), `media` (0,25–0,50), `baixa` (0,10–0,25): faixas da similaridade lexical das manchetes;
- `quase0` (< 0,10): controle; mede se o método junta coisas sem nada em comum;
- `idiomas` / `idiomas_sem_gancho`: idiomas diferentes, com ou sem um "gancho" em comum (número ou palavra latina de 4+ letras fora o nome
  do tópico, ex.: PAX, 2027, Season 27): onde estão os positivos que a similaridade lexical não vê.

O viés de usar a régua lexical para sortear é corrigido pelos blocos de dias agrupados inteiros (clusters.toml),
que contêm todos os pares de um período, sem sorteio.

- `semantica` (só com `--semantic`): embedding alto (cosseno >= 0,80) e letras baixas (< 0,25), excluindo pares já
  rotulados. São os casos que a régua lexical nunca sortearia; medem acerto e erro do embedding onde ele discorda.

Uso:
  uv run python -m tracker.golden.sample --out data/golden/t1_candidatos.toml
  uv run python -m tracker.golden.sample --semantic --out data/golden/t1_candidatos_semantica.toml
"""

import argparse
import itertools
import random
import re
from collections.abc import Iterable
from pathlib import Path

import psycopg

from core.db.settings import DbSettings
from tracker.golden.items import Item, load_real
from tracker.golden.lexical import normalize, title_similarity

WINDOW_SECONDS = 3 * 86400
STRATA = [("alta", 0.50, 1.01), ("media", 0.25, 0.50), ("baixa", 0.10, 0.25), ("quase0", 0.0, 0.10)]
QUOTAS = {"alta": 8, "media": 12, "baixa": 8, "quase0": 4, "idiomas": 10, "idiomas_sem_gancho": 3}
TOPIC_WORDS = {"traitors", "divinity", "larian", "apex", "legends", "the"}


def hooks(title: str) -> set[str]:
    """Números e palavras latinas de 4+ letras, sem as palavras do nome do tópico."""
    words = set(re.findall(r"[a-z]{4,}|\d{2,}", normalize(title)))
    return words - TOPIC_WORDS


def candidate_pairs(items: Iterable[Item]) -> list[tuple[float, Item, Item]]:
    by_topic: dict[str, list[Item]] = {}
    for it in items:
        by_topic.setdefault(it.topic, []).append(it)
    out = []
    for group in by_topic.values():
        group.sort(key=lambda x: x.published_at)
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                if (b.published_at - a.published_at).total_seconds() > WINDOW_SECONDS:
                    break
                out.append((title_similarity(a.title, b.title), a, b))
    return out


def stratum_of(sim: float, a: Item, b: Item) -> str:
    if a.language != b.language:
        return "idiomas" if hooks(a.title) & hooks(b.title) else "idiomas_sem_gancho"
    return next(name for name, lo, hi in STRATA if lo <= sim < hi)


def sample(items: list[Item], seed: int = 20261226, quotas: dict[str, int] = QUOTAS) -> list[dict]:
    rng = random.Random(seed)
    pools: dict[tuple[str, str], list] = {}
    for sim, a, b in candidate_pairs(items):
        pools.setdefault((a.topic, stratum_of(sim, a, b)), []).append((sim, a, b))
    chosen = []
    for (topic, stratum), pool in sorted(pools.items(), key=lambda kv: kv[0]):
        quota = quotas.get(stratum, 0)
        for sim, a, b in rng.sample(pool, min(quota, len(pool))):
            chosen.append({"topic": topic, "stratum": stratum, "similarity": round(sim, 3), "a": a, "b": b,
                           "pool_size": len(pool)})
    return chosen


SEMANTIC_MIN = 0.80
LEXICAL_MAX = 0.25
SEMANTIC_QUOTA = 6


def sample_semantic(items: list[Item], vectors: dict[str, list[float]], exclude: set[frozenset],
                    seed: int = 20261226, quota: int = SEMANTIC_QUOTA) -> list[dict]:
    """Pares com embedding parecido e manchete diferente, por tópico, fora dos pares já rotulados."""
    from tracker.embed import cosine

    rng = random.Random(seed)
    pools: dict[str, list] = {}
    for lex, a, b in candidate_pairs(i for i in items if i.key in vectors):
        if lex >= LEXICAL_MAX or frozenset((a.key, b.key)) in exclude:
            continue
        sem = cosine(vectors[a.key], vectors[b.key])
        if sem >= SEMANTIC_MIN:
            pools.setdefault(a.topic, []).append((sem, a, b))
    chosen = []
    for topic, pool in sorted(pools.items()):
        for sem, a, b in rng.sample(pool, min(quota, len(pool))):
            chosen.append({"topic": topic, "stratum": "semantica", "similarity": round(sem, 3), "a": a, "b": b,
                           "pool_size": len(pool)})
    return chosen


def _q(s: str | None) -> str:
    return '"' + (s or "").replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_candidates(chosen: list[dict], path: Path, prefix: str = "p") -> None:
    lines = ["# Pares candidatos do T1 para rotular (gerado; fora do git: tem manchetes).", ""]
    for i, c in enumerate(chosen, 1):
        a, b = c["a"], c["b"]
        lines += [
            "[[pair]]",
            f'id = "{prefix}{i:03d}"',
            f'topic = "{c["topic"]}"',
            f'stratum = "{c["stratum"]}"',
            f"similarity = {c['similarity']}",
            f"pool_size = {c['pool_size']}",
            f"a = {_q(a.key)}",
            f"b = {_q(b.key)}",
            f"a_title = {_q(a.title)}",
            f"b_title = {_q(b.title)}",
            f"a_meta = {_q(f'{a.language} {a.published_at:%Y-%m-%d %H:%M} {a.source_name}')}",
            f"b_meta = {_q(f'{b.language} {b.published_at:%Y-%m-%d %H:%M} {b.source_name}')}",
            "",
        ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--topic", action="append", help="tópico (repita); padrão todos")
    parser.add_argument("--out", type=Path, default=Path("data/golden/t1_candidatos.toml"))
    parser.add_argument("--seed", type=int, default=20261226)
    parser.add_argument("--semantic", action="store_true", help="estrato semantica (precisa de tracker.cli embed)")
    args = parser.parse_args()
    with psycopg.connect(DbSettings().conninfo("agent_ro")) as conn:
        items = list({i.key: i for i in load_real(conn, args.topic).values()}.values())
        if args.semantic:
            from tracker.embed import load_vectors
            from tracker.golden.score import load_pairs

            vectors = load_vectors(conn)
    if args.semantic:
        done = {frozenset((p.a, p.b)) for p in load_pairs()}
        chosen = sample_semantic(items, vectors, done, args.seed)
        write_candidates(chosen, args.out, prefix="q")
    else:
        chosen = sample(items, args.seed)
        write_candidates(chosen, args.out)
    print(f"{len(chosen)} pares em {args.out}")


if __name__ == "__main__":
    main()
