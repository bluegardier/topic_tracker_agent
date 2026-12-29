"""Acompanhamento das duas semanas do T4: uma linha por dia (todos os tópicos), a partir de `agent.day_run`,
`agent.delivery`, `agent.feedback` e `agent.run_error`, e a taxa de "repetida" contra o alvo registrado (≤10%).

Taxa de repetida = entregas marcadas `repetida` / entregas que receberam algum feedback. Entrega sem feedback não
entra (não dá para saber); por isso a cobertura do feedback aparece junto: taxa com 2 entregas avaliadas não decide.

Uso:
  uv run python -m tracker.golden.daily_report --since 2026-12-30            # imprime a tabela
  uv run python -m tracker.golden.daily_report --since 2026-12-30 --update   # reescreve a tabela no doc
"""

import argparse
import re
from datetime import date
from pathlib import Path

import psycopg

from core.db.settings import DbSettings

DOC = Path("docs/roadmap/t4_acompanhamento.md")
TARGET = 0.10
START, END = "<!-- daily_report:start -->", "<!-- daily_report:end -->"


def rows(conn: psycopg.Connection, since: date, until: date | None = None) -> list[dict]:
    return [dict(zip(("day", "topics", "stories", "delivered", "hidden", "errors", "rated", "repeated", "useful",
                      "irrelevant"), r)) for r in conn.execute(
        """
        WITH d AS (
            SELECT d.day, count(*) AS topics, sum(d.stories) AS stories, sum(d.delivered) AS delivered,
                   sum((SELECT coalesce(sum(v::int), 0) FROM jsonb_each_text(d.hidden) AS h(k, v))) AS hidden
            FROM agent.day_run d WHERE d.day >= %(since)s AND (%(until)s::date IS NULL OR d.day <= %(until)s)
            GROUP BY d.day),
        f AS (
            SELECT e.day, count(DISTINCT e.delivery_id) AS rated,
                   count(DISTINCT e.delivery_id) FILTER (WHERE f.kind = 'repetida') AS repeated,
                   count(DISTINCT e.delivery_id) FILTER (WHERE f.kind = 'util') AS useful,
                   count(DISTINCT e.delivery_id) FILTER (WHERE f.kind = 'irrelevante') AS irrelevant
            FROM agent.delivery e JOIN agent.feedback f USING (delivery_id) GROUP BY e.day),
        r AS (SELECT day, count(*) AS errors FROM agent.run_error GROUP BY day)
        SELECT d.day, d.topics, d.stories, d.delivered, d.hidden, coalesce(r.errors, 0), coalesce(f.rated, 0),
               coalesce(f.repeated, 0), coalesce(f.useful, 0), coalesce(f.irrelevant, 0)
        FROM d LEFT JOIN f USING (day) LEFT JOIN r USING (day) ORDER BY d.day
        """, {"since": since, "until": until})]


def render(items: list[dict]) -> str:
    out = ["| Dia | Tópicos | Histórias | Entregues | Ocultas | Erros | Avaliadas | Repetidas | Úteis | Irrelevantes |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    out += [f"| {r['day']} | {r['topics']} | {r['stories']} | {r['delivered']} | {r['hidden']} | {r['errors']} | "
            f"{r['rated']} | {r['repeated']} | {r['useful']} | {r['irrelevant']} |" for r in items]
    delivered = sum(r["delivered"] for r in items)
    rated, repeated = sum(r["rated"] for r in items), sum(r["repeated"] for r in items)
    rate = repeated / rated if rated else None
    verdict = "sem feedback ainda" if rate is None else ("dentro do alvo" if rate <= TARGET else "ACIMA do alvo")
    out += ["", f"Total: {len(items)} dia(s), {delivered} entregas, {rated} avaliadas "
                f"({rated / delivered:.0%} de cobertura)" if delivered else f"Total: {len(items)} dia(s), 0 entregas",
            f"Taxa de repetida: {repeated}/{rated}" + (f" = {rate:.0%}" if rate is not None else "")
            + f" (alvo ≤{TARGET:.0%}): {verdict}."]
    return "\n".join(out)


def update_doc(text: str, table: str) -> str:
    pattern = re.compile(re.escape(START) + ".*?" + re.escape(END), re.S)
    if not pattern.search(text):
        raise ValueError(f"marcadores {START} / {END} não encontrados no doc")
    return pattern.sub(lambda _: f"{START}\n{table}\n{END}", text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", type=date.fromisoformat, required=True)
    parser.add_argument("--until", type=date.fromisoformat)
    parser.add_argument("--update", action="store_true", help=f"reescreve a tabela em {DOC}")
    args = parser.parse_args()
    with psycopg.connect(DbSettings().conninfo("agent_rw")) as conn:
        table = render(rows(conn, args.since, args.until))
    if args.update:
        DOC.write_text(update_doc(DOC.read_text(encoding="utf-8"), table), encoding="utf-8")
        print(f"tabela atualizada em {DOC}")
    else:
        print(table)


if __name__ == "__main__":
    main()
