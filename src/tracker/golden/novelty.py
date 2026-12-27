"""Golden set de novidade do T2 (camada 4): carrega os casos, monta a linha do tempo de entrada e confere o arquivo.

Regras em docs/agente/novidade.md. Dois arquivos com o mesmo formato de caso:
- evals/t2/novidade.toml: casos reais; os artigos de um caso são os membros da história (evals/t1/clusters.toml)
  publicados naquele dia (UTC), calculados aqui;
- evals/t2/novidade_sinteticos.toml: tópicos `syn_*`, com artigos próprios e a lista `articles` em cada caso.

Uso: `uv run python -m tracker.golden.novelty` mostra o resumo (rótulos, recortes, artigos por caso).
"""

import tomllib
from collections import Counter
from dataclasses import dataclass, field
from datetime import timezone
from pathlib import Path

from tracker.golden.items import Item, load_synthetic

REAL = Path("evals/t2/novidade.toml")
SYNTHETIC = Path("evals/t2/novidade_sinteticos.toml")
CLUSTERS = Path("evals/t1/clusters.toml")
NOVELTY = ("new", "update", "repeat")
STATUS = ("confirmado", "rumor")


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    major: bool
    status: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Case:
    id: str
    topic: str
    story: str
    day: str  # AAAA-MM-DD, UTC
    holdout: bool
    novelty: str
    tags: tuple[str, ...]
    facts: tuple[Fact, ...]
    articles: tuple[str, ...] = ()  # só nos sintéticos; nos reais vem de case_articles()
    forbidden: tuple[str, ...] = ()
    synthetic: bool = False

    @property
    def major_facts(self) -> list[Fact]:
        return [f for f in self.facts if f.major]


@dataclass
class Golden:
    cases: list[Case]
    background: dict[str, list[str]] = field(default_factory=dict)

    def timeline(self, case: Case) -> list[str]:
        """Entrada do caso: estado inicial do tópico + fatos de todos os casos anteriores (do gabarito, nunca do agente)."""
        before = [c for c in self.cases if c.topic == case.topic and (c.day, c.id) < (case.day, case.id)]
        return list(self.background.get(case.topic, [])) + [f.text for c in before for f in c.facts]


def _parse(path: Path, synthetic: bool) -> tuple[list[Case], dict[str, list[str]]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    cases = [
        Case(
            c["id"], c["topic"], c["story"], c["day"], c["holdout"], c["novelty"], tuple(c.get("tags", [])),
            tuple(Fact(f["id"], f["text"], f["major"], f["status"], tuple(f["sources"])) for f in c.get("fact", [])),
            tuple(c.get("articles", [])), tuple(c.get("forbidden", [])), synthetic,
        )
        for c in data.get("case", [])
    ]
    return cases, {b["topic"]: b["facts"] for b in data.get("background", [])}


def load(real: Path = REAL, synthetic: Path = SYNTHETIC) -> Golden:
    cases, background = [], {}
    for path, syn in ((real, False), (synthetic, True)):
        if path.exists():
            c, b = _parse(path, syn)
            cases += c
            background |= b
    cases.sort(key=lambda c: (c.topic, c.day, c.id))
    return Golden(cases, background)


def story_members(clusters: Path = CLUSTERS) -> dict[str, list[str]]:
    """Membros de cada história do gabarito do T1 (uma história pode estar nos dois blocos)."""
    out: dict[str, list[str]] = {}
    for b in tomllib.loads(clusters.read_text(encoding="utf-8"))["block"]:
        for s in b["story"]:
            out.setdefault(s["id"], []).extend(m for m in s["members"] if m not in out.get(s["id"], []))
    return out


def case_articles(case: Case, items: dict[str, Item], members: dict[str, list[str]]) -> list[Item]:
    """Artigos do caso em ordem de publicação. `items`: reais (load_real) e/ou sintéticos (synthetic_items)."""
    if case.synthetic:
        keys = case.articles
    else:
        keys = [k for k in members.get(case.story, [])
                if k in items and items[k].published_at.astimezone(timezone.utc).date().isoformat() == case.day]
    return sorted((items[k] for k in keys if k in items), key=lambda a: (a.published_at, a.key))


def synthetic_items(path: Path = SYNTHETIC) -> dict[str, Item]:
    return load_synthetic(path)


def check(golden: Golden) -> list[str]:
    """Erros de formato e de regra (o que dá para conferir sem o banco)."""
    errors = []
    ids = Counter(c.id for c in golden.cases) + Counter(f.id for c in golden.cases for f in c.facts)
    errors += [f"id repetido: {i}" for i, n in ids.items() if n > 1]
    seen = Counter((c.topic, c.story, c.day) for c in golden.cases)
    errors += [f"história e dia repetidos: {k}" for k, n in seen.items() if n > 1]
    delivered: set[tuple[str, str]] = set()
    for c in golden.cases:  # já em ordem de (tópico, dia, id)
        if c.novelty not in NOVELTY:
            errors.append(f"{c.id}: novelty inválido {c.novelty!r}")
        if c.topic not in golden.background:
            errors.append(f"{c.id}: tópico sem background")
        has_major = bool(c.major_facts)
        if (c.novelty == "repeat") == has_major:
            errors.append(f"{c.id}: {c.novelty} {'com' if has_major else 'sem'} fato principal")
        if c.novelty == "new" and (c.topic, c.story) in delivered:
            errors.append(f"{c.id}: new numa história já entregue (seria update)")
        if c.novelty == "update" and (c.topic, c.story) not in delivered:
            errors.append(f"{c.id}: update numa história nunca entregue (seria new)")
        if c.novelty != "repeat":
            delivered.add((c.topic, c.story))
        for f in c.facts:
            if f.status not in STATUS:
                errors.append(f"{f.id}: status inválido {f.status!r}")
            if not 1 <= len(f.sources) <= 3:
                errors.append(f"{f.id}: precisa de 1 a 3 fontes")
            if c.synthetic and not set(f.sources) <= set(c.articles):
                errors.append(f"{f.id}: fonte fora dos artigos do caso")
        if c.synthetic != bool(c.articles):
            errors.append(f"{c.id}: `articles` só (e sempre) nos sintéticos")
    return errors


def summary(golden: Golden) -> str:
    out = [f"{len(golden.cases)} casos ({sum(c.synthetic for c in golden.cases)} sintéticos), "
           f"holdout {sum(c.holdout for c in golden.cases)}"]
    for part, cs in (("dev", [c for c in golden.cases if not c.holdout]), ("holdout", [c for c in golden.cases if c.holdout])):
        out.append(f"{part}: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(c.novelty for c in cs).items())))
    tags = Counter(t for c in golden.cases for t in c.tags)
    out.append("recortes: " + ", ".join(f"{t} {n}" for t, n in tags.most_common()))
    out.append(f"fatos: {sum(len(c.major_facts) for c in golden.cases)} principais, "
               f"{sum(len(c.facts) - len(c.major_facts) for c in golden.cases)} secundários")
    return "\n".join(out)


def main() -> None:
    g = load()
    errors = check(g)
    print(summary(g))
    if errors:
        raise SystemExit("\n".join(["", "ERROS:"] + errors))


if __name__ == "__main__":
    main()
