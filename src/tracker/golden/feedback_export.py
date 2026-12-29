"""Feedback da página vira caso candidato do gabarito (regra "bug vira caso" do BOAS_PRATICAS_GOLDEN_SET.md).

Cada feedback `repetida`, `irrelevante` ou `categoria_errada` (`agent.feedback`) vira um caso em
`data/golden/feedback_candidatos.toml`, fora do git. O caso já traz o rótulo sugerido, as chaves `gn:` dos
artigos da entrega e o que o agente tinha decidido. A revisão humana leva o caso para `evals/t2/`, num commit
separado ("gabarito revisado"):
- `repetida`: caso de novidade com ouro `repeat` (o agente entregou `new`/`update`);
- `irrelevante`: caso de triagem com ouro `relevant = false`;
- `categoria_errada`: caso de triagem com a categoria sugerida pelo usuário.
`util` não vira caso: confirma o acerto.

Uso: uv run python -m tracker.golden.feedback_export
"""

import argparse
import json
from pathlib import Path

import psycopg

from core.db.settings import DbSettings
from tracker.golden.items import article_key

OUT = Path("data/golden/feedback_candidatos.toml")
KINDS = ["repetida", "irrelevante", "categoria_errada"]


def candidates(conn_rw: psycopg.Connection) -> list[dict]:
    rows = conn_rw.execute(
        """
        SELECT f.feedback_id, f.kind, f.category_suggested, f.note, f.created_at, d.delivery_id, t.slug, d.day,
               d.story_id, d.headline, d.category, d.novelty,
               array(SELECT DISTINCT x FROM unnest(d.source_article_ids || coalesce(
                   (SELECT array_agg(df.article_id) FROM agent.delivered_fact df
                    WHERE df.delivery_id = d.delivery_id AND df.article_id IS NOT NULL), '{}')) AS x)
        FROM agent.feedback f
        JOIN agent.delivery d USING (delivery_id)
        JOIN core.topic t ON t.topic_id = d.topic_id
        WHERE f.kind = ANY(%s)
        ORDER BY f.created_at, f.feedback_id
        """,
        (KINDS,),
    ).fetchall()
    out = []
    for (fid, kind, suggested, note, created, did, slug, day, story_id, headline, category, novelty,
         article_ids) in rows:
        keys = [article_key(gn, url) for gn, url in conn_rw.execute(
            "SELECT gn_id, canonical_url FROM core.article WHERE article_id = ANY(%s) ORDER BY article_id",
            (list(article_ids),))]
        case = {"id": f"fb_{fid}", "topic": slug, "day": day.isoformat(), "story_id": story_id or 0,
                "delivery_id": did, "headline": headline, "articles": keys, "agent_category": category,
                "agent_novelty": novelty, "feedback": kind, "created_at": created.isoformat(timespec="seconds")}
        if kind == "repetida":
            case |= {"golden": "novidade", "suggested_novelty": "repeat"}
        elif kind == "irrelevante":
            case |= {"golden": "triagem", "suggested_relevant": False}
        else:
            case |= {"golden": "triagem", "suggested_category": suggested}
        if note:
            case["note"] = note
        out.append(case)
    return out


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)  # string TOML básica: as mesmas regras de escape do JSON


def to_toml(cases: list[dict]) -> str:
    lines = ["# Casos candidatos vindos do feedback da página (tracker.golden.feedback_export). Fora do git:",
             "# revisar cada um e levar para evals/t2/ num commit separado.", ""]
    for c in cases:
        lines.append("[[case]]")
        lines += [f"{k} = {_toml_value(v)}" for k, v in c.items()]
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    with psycopg.connect(DbSettings().conninfo("agent_rw")) as conn:
        cases = candidates(conn)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(to_toml(cases), encoding="utf-8")
    print(f"{len(cases)} caso(s) candidato(s) em {args.out}")


if __name__ == "__main__":
    main()
