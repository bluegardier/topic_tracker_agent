"""Itens do golden set do T1: artigos reais (pelo gn_id ou URL canônica) e sintéticos (evals/t1/sinteticos.toml).

Chave estável, nunca article_id (renumerado se o core for reprocessado):
- `gn:<gn_id>` para artigos do Google News;
- `url:<canonical_url>` para artigos só com URL (GDELT);
- `syn:<id>` para artigos sintéticos.
"""

import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg

EVALS = Path("evals/t1")
# Decisão de 2026-12-26: só notícias em português e inglês (o usuário lê só essas duas línguas).
LANGUAGES = ("pt", "en")


@dataclass(frozen=True)
class Item:
    key: str
    topic: str
    title: str
    language: str | None
    published_at: datetime
    source_name: str | None = None
    text: str | None = None


def golden_gn_ids(evals: Path = Path("evals")) -> list[str]:
    """gn_id de todos os artigos reais citados nos golden sets (pares, blocos e categorias)."""
    keys = set()
    pares = evals / "t1" / "pares.toml"
    if pares.exists():
        for p in tomllib.loads(pares.read_text(encoding="utf-8")).get("pair", []):
            keys |= {p["a"], p["b"]}
    blocks = evals / "t1" / "clusters.toml"
    if blocks.exists():
        for b in tomllib.loads(blocks.read_text(encoding="utf-8")).get("block", []):
            for s in b["story"]:
                keys |= set(s["members"])
    cats = evals / "t2" / "categorias.toml"
    if cats.exists():
        keys |= {a["key"] for a in tomllib.loads(cats.read_text(encoding="utf-8")).get("article", [])}
    return sorted(k.removeprefix("gn:") for k in keys if k.startswith("gn:"))


def article_key(gn_id: str | None, canonical_url: str | None) -> str:
    return f"gn:{gn_id}" if gn_id else f"url:{canonical_url}"


def load_synthetic(path: Path = EVALS / "sinteticos.toml") -> dict[str, Item]:
    if not path.exists():
        return {}
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    out = {}
    for a in data.get("article", []):
        key = f"syn:{a['id']}"
        out[key] = Item(key, a["topic"], a["title"], a["language"], a["published_at"], a.get("source"), a.get("text"))
    return out


def load_real(
    conn: psycopg.Connection, topic_slugs: list[str] | None = None, languages: tuple[str, ...] = LANGUAGES
) -> dict[str, Item]:
    rows = conn.execute(
        """
        SELECT a.gn_id, a.canonical_url, t.slug, a.title, a.language, a.published_at, a.source_name, a.text
        FROM core.article a
        JOIN core.v_article_topic v USING (article_id)
        JOIN core.topic t ON t.topic_id = v.topic_id
        WHERE a.published_at IS NOT NULL AND (%(slugs)s::text[] IS NULL OR t.slug = ANY(%(slugs)s))
          AND a.language = ANY(%(langs)s)
        """,
        {"slugs": topic_slugs, "langs": list(languages)},
    ).fetchall()
    items = {
        article_key(gn, url): Item(article_key(gn, url), slug, title, lang, pub, src, text)
        for gn, url, slug, title, lang, pub, src, text in rows
    }
    return add_aliases(conn, items)


def add_aliases(conn: psycopg.Connection, by_key: dict) -> dict:
    """Apelidos: dois gn_id que resolveram para a mesma URL viram um artigo só (o gn_id do segundo some de
    core.article). As aparições guardam todos, então a chave antiga continua achando o artigo."""
    aliases = conn.execute(
        """
        SELECT DISTINCT s.gn_id, a.gn_id, a.canonical_url
        FROM core.article_sighting s JOIN core.article a USING (article_id)
        WHERE s.gn_id IS NOT NULL AND s.gn_id IS DISTINCT FROM a.gn_id
        """
    ).fetchall()
    for old, gn, url in aliases:
        target = by_key.get(article_key(gn, url))
        if target is not None:
            by_key.setdefault(f"gn:{old}", target)
    return by_key
