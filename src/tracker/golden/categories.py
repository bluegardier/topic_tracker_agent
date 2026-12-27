"""Golden set de categoria de notícia (`categories-v2`, regras em docs/agente/categorias.md).

Casos:
- artigos avulsos do The Traitors e do Apex em `evals/t2/categorias.toml` (história de um artigo só);
- histórias do Divinity em `evals/t1/clusters.toml` (campo `category`; a história inteira é um caso).
Só casos relevantes ao tópico têm categoria; os irrelevantes ficam de fora da nota de categoria.

Métricas: acurácia, F1 macro, matriz de confusão e precisão do `misc` (misc errado esconde notícia boa do resumo:
é o erro caro). Dev e holdout separados; holdout não é usado para ajustar nada.

Uso:
  uv run python -m tracker.golden.categories sample           # sorteia candidatos (data/golden/, fora do git)
  uv run python -m tracker.golden.categories score --method regras
"""

import argparse
import random
import re
import tomllib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg

from core.db.settings import DbSettings
from tracker.golden.items import EVALS, Item, load_real

CATEGORIES = ("oficial", "rumor", "bastidores", "patch_notes", "andamento", "polemica", "misc")
LABELS = Path("evals/t2/categorias.toml")
CANDIDATES = Path("data/golden/t2_categorias_candidatos.toml")
SEED = 20261226
RANDOM_PER_TOPIC = 40
DIRECTED_PER_TOPIC = 20
# Busca dirigida: palavras que costumam marcar as categorias raras (rumor, polêmica).
DIRECTED = re.compile(
    r"\b(leak\w*|rumou?r\w*|reportedly|tease\w*|could|may|vaz\w*|cotad\w*|especula\w*|backlash|controvers\w*|"
    r"slam\w*|lawsuit|sued|fired|layoffs?|cancel\w*|feud|fight\w*|row|blasts?|criticis\w*|pol[eê]mic\w*|"
    r"briga\w*|critica\w*|cr[ií]tica\w*|demit\w*|processo|ban(ned)?)\b",
    re.IGNORECASE,
)

# Baseline `regras`: primeira regra que casa decide; senão, FALLBACK.
RULES: list[tuple[str, re.Pattern]] = [
    ("misc", re.compile(
        r"\b(best|top \d+|tier list|codes?|c[oó]digos|how to|como |guide|guia|tips|everything we know|tudo (o )?que sabemos|"
        r"ranked|ranking|explained|what is|who is|quem [eé]|o que [eé]|retrospectiva|recap of the year|of 2026|de 2026|"
        r"quiz|wordle|deals?|sale|promo\w*|desconto)\b", re.IGNORECASE)),
    ("rumor", re.compile(r"\b(leak\w*|rumou?r\w*|reportedly|could|may be|might|teases?|hint\w*|vaz\w*|cotad\w*|especula\w*|pode )\b",
                         re.IGNORECASE)),
    ("polemica", re.compile(
        r"\b(backlash|controvers\w*|slam\w*|lawsuit|sued|fired|layoffs?|cancel\w*|feud|fight\w*|blasts?|furious|fuming|"
        r"criticis\w*|pol[eê]mic\w*|briga\w*|cr[ií]tica\w*|demit\w*|ban(ned)?|cheat\w*)\b", re.IGNORECASE)),
    ("bastidores", re.compile(
        r"\b(interview|entrevista|says|said|reveals why|explains|behind|bastidores|developer|director|diretor|host|"
        r"apresentador\w*|opens up|admits?|on why)\b", re.IGNORECASE)),
    ("patch_notes", re.compile(
        r"\b(patch\w*|hotfix\w*|nerf\w*|buff\w*|balance changes|notas da atualiza\w*|update notes)\b", re.IGNORECASE)),
    ("andamento", re.compile(
        r"\b(update|atualiza\w*|event|evento|season \d+ (split|battle pass)|episode|epis[oó]dio|eliminat\w*|"
        r"eliminad\w*|banished|murdered|winner|vencedor\w*|wins?|final|finale|results?|resultado)\b", re.IGNORECASE)),
]
FALLBACK = "oficial"


def rules(titles: list[str]) -> str:
    """Categoria por palavra-chave; numa história com vários artigos, vence o voto da maioria."""
    votes = Counter()
    for title in titles:
        votes[next((cat for cat, rx in RULES if rx.search(title)), FALLBACK)] += 1
    return votes.most_common(1)[0][0]


METHODS: dict[str, Callable[[list[str]], str]] = {"regras": rules}


@dataclass(frozen=True)
class Case:
    id: str
    topic: str
    titles: tuple[str, ...]
    category: str
    holdout: bool
    origin: str  # "artigo" (avulso) ou "historia" (bloco do Divinity)


def load_cases(items: dict[str, Item], labels: Path = LABELS, blocks: Path = EVALS / "clusters.toml") -> list[Case]:
    cases = []
    for a in tomllib.loads(labels.read_text(encoding="utf-8")).get("article", []):
        if a["relevant"]:
            cases.append(Case(a["key"], a["topic"], (items[a["key"]].title,), a["category"], a["holdout"], "artigo"))
    for b in tomllib.loads(blocks.read_text(encoding="utf-8")).get("block", []):
        for s in b["story"]:
            if s.get("relevant") and s.get("category"):
                titles = tuple(items[k].title for k in s["members"] if k in items)
                cases.append(Case(f"{b['id']}/{s['id']}", b["topic"], titles, s["category"], b["holdout"], "historia"))
    for c in cases:
        if c.category not in CATEGORIES:
            raise ValueError(f"categoria inválida em {c.id}: {c.category}")
    return cases


@dataclass
class Scores:
    n: int
    accuracy: float
    macro_f1: float
    per_class: dict[str, tuple[float, float, float, int]]  # precisão, recall, F1, suporte
    confusion: Counter  # (ouro, previsto) -> n


def evaluate(gold: list[str], pred: list[str]) -> Scores:
    confusion = Counter(zip(gold, pred))
    per_class = {}
    for cat in CATEGORIES:
        tp = confusion[(cat, cat)]
        fp = sum(v for (g, p), v in confusion.items() if p == cat and g != cat)
        fn = sum(v for (g, p), v in confusion.items() if g == cat and p != cat)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per_class[cat] = (prec, rec, f1, tp + fn)
    present = [c for c in CATEGORIES if per_class[c][3] > 0]
    macro = sum(per_class[c][2] for c in present) / len(present) if present else 0.0
    acc = sum(confusion[(c, c)] for c in CATEGORIES) / len(gold) if gold else 0.0
    return Scores(len(gold), acc, macro, per_class, confusion)


def format_scores(title: str, s: Scores) -> list[str]:
    out = [f"## {title}: n={s.n} acurácia={s.accuracy:.2f} F1 macro={s.macro_f1:.2f}"]
    out.append(f"{'categoria':11} {'P':>5} {'R':>5} {'F1':>5} {'n':>4}")
    for cat, (p, r, f1, n) in s.per_class.items():
        out.append(f"{cat:11} {p:5.2f} {r:5.2f} {f1:5.2f} {n:4d}")
    out.append("matriz (linha = ouro, coluna = previsto): " + " ".join(c[:5] for c in CATEGORIES))
    for g in CATEGORIES:
        out.append(f"{g:11} " + " ".join(f"{s.confusion[(g, p)]:5d}" for p in CATEGORIES))
    return out


def sample(items: dict[str, Item], topics: tuple[str, ...] = ("traitors", "apex"), seed: int = SEED) -> list[dict]:
    """40 artigos ao acaso + 20 dirigidos (palavras de rumor/polêmica) por tópico, sem repetir."""
    rng = random.Random(seed)
    out = []
    for topic in topics:
        pool = sorted((i for i in items.values() if i.topic == topic), key=lambda i: i.key)
        pool = list({i.key: i for i in pool}.values())  # apelidos de gn_id apontam para o mesmo artigo
        chosen = rng.sample(pool, RANDOM_PER_TOPIC)
        keys = {i.key for i in chosen}
        directed = [i for i in pool if i.key not in keys and DIRECTED.search(i.title)]
        out += [{"item": i, "sampled": "aleatorio"} for i in chosen]
        out += [{"item": i, "sampled": "dirigido"} for i in rng.sample(directed, min(DIRECTED_PER_TOPIC, len(directed)))]
    return out


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_candidates(rows: list[dict], path: Path = CANDIDATES) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Candidatos do golden de categoria (com manchetes: fora do git).", ""]
    for r in rows:
        i = r["item"]
        lines += ["[[article]]", f"key = {_q(i.key)}", f'topic = "{i.topic}"', f'sampled = "{r["sampled"]}"',
                  f"meta = {_q(f'{i.language} {i.published_at:%Y-%m-%d} {i.source_name or chr(63)}')}",
                  f"title = {_q(i.title)}", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def relevance_rate(labels: Path = LABELS) -> str:
    arts = [a for a in tomllib.loads(labels.read_text(encoding="utf-8")).get("article", []) if a["sampled"] == "aleatorio"]
    by_topic = Counter(a["topic"] for a in arts)
    rel = Counter(a["topic"] for a in arts if a["relevant"])
    return ", ".join(f"{t} {rel[t]}/{n}" for t, n in sorted(by_topic.items()))


def score(items: dict[str, Item], method: str) -> str:
    cases = load_cases(items)
    fn = METHODS[method]
    lines = [f"# T2 categorias: método `{method}` — {datetime.now():%Y-%m-%d %H:%M}",
             f"casos relevantes: {len(cases)} (artigos {sum(c.origin == 'artigo' for c in cases)}, "
             f"histórias {sum(c.origin == 'historia' for c in cases)})",
             "distribuição no ouro: " + ", ".join(f"{k} {v}" for k, v in Counter(c.category for c in cases).most_common()),
             "relevantes no sorteio aleatório (ruído da busca): " + relevance_rate(),
             ""]
    for name, subset in (("dev", [c for c in cases if not c.holdout]), ("holdout", [c for c in cases if c.holdout])):
        s = evaluate([c.category for c in subset], [fn(list(c.titles)) for c in subset])
        lines += format_scores(name, s) + [""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sample")
    p = sub.add_parser("score")
    p.add_argument("--method", choices=list(METHODS), default="regras")
    args = parser.parse_args()
    with psycopg.connect(DbSettings().conninfo("agent_ro")) as conn:
        items = load_real(conn)
    if args.cmd == "sample":
        rows = sample(items)
        write_candidates(rows)
        print(f"{len(rows)} artigos em {CANDIDATES}")
    else:
        text = score(items, args.method)
        out = Path("saida") / f"t2_categorias_{args.method}_{datetime.now():%Y%m%d_%H%M%S}.txt"
        out.parent.mkdir(exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(text + f"\n(gravado em {out})")


if __name__ == "__main__":
    main()
