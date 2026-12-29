"""Medições que fecham o T2: o crítico vale o custo? E rodar em paralelo funciona?

`critic`: roda o grafo da história, com crítico, em cada história de uma série de dias, sem gravar. Os LLMs passam por
um contador, que registra cada chamada em ordem. Assim uma rodada só dá o par "com × sem crítico" sem o ruído de
amostragem de duas rodadas: o texto **sem crítico** é o rascunho que chegou ao crítico pela primeira vez (já passou
pelas regras em código, que rodam nos dois modos); o texto **com crítico** é o final. O custo do crítico são as
chamadas dele mais as reescritas que ele provocou.

`timing`: roda o grafo do dia inteiro nos dias com mais histórias, uma por vez e em paralelo, e conta os erros
passageiros (429) que o contador viu.

A linha do tempo vem das entregas já gravadas (`agent.delivery`), igual nos dois modos. Nada é gravado.

Uso:
  uv run python -m tracker.golden.day_bench critic --topic divinity --start 2026-11-28 --end 2026-12-26
  uv run python -m tracker.golden.day_bench timing --topic divinity --start 2026-11-28 --end 2026-12-26 --days 3
"""

import argparse
import asyncio
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

from core.db.settings import DbSettings
from tracker.graph import Llms, build_day_graph, build_story_graph, default_llms, new_day_state, new_story_state
from tracker.node_errors import classify
from tracker.topic_spec import load_spec

NODES = ("triage", "novelty", "summary", "critic")


class Counted:
    """Embrulha um LLM: registra nó, saída (ou tipo de erro) e tempo de cada chamada, na ordem."""

    def __init__(self, inner: Any, node: str, events: list[dict]):
        self.inner, self.node, self.events = inner, node, events

    async def ainvoke(self, messages):
        start = time.perf_counter()
        try:
            out = await self.inner.ainvoke(messages)
        except Exception as e:
            self.events.append({"node": self.node, "error": classify(e), "s": time.perf_counter() - start})
            raise
        self.events.append({"node": self.node, "out": out, "s": time.perf_counter() - start})
        return out


def counted(base: Llms, events: list[dict]) -> Llms:
    return Llms(**{n: Counted(getattr(base, n), n, events) for n in NODES})


def days_between(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def load_stories(spec, day: date, ro, rw) -> list[dict]:
    from tracker.graph import db_loader
    return db_loader(spec, day, {"configurable": {"conn_ro": ro, "conn_rw": rw}})


# ---------------------------------------------------------------- crítico

def analyze(story: dict, out: dict | None, events: list[dict], seconds: float, error: str | None) -> dict:
    ok = [e for e in events if "out" in e]
    first_critic = next((i for i, e in enumerate(ok) if e["node"] == "critic"), None)
    before = [e for e in ok[:first_critic] if e["node"] == "summary"] if first_critic is not None else []
    rejections = []
    last_summary = None
    for e in ok:
        if e["node"] == "summary":
            last_summary = e["out"]
        elif e["node"] == "critic" and not e["out"].approved:
            rejections.append({"problems": e["out"].problems, "headline": last_summary.headline,
                               "summary": last_summary.summary})
    critic_cost = [e for e in ok[first_critic:] if e["node"] in ("critic", "summary")] if first_critic is not None else []
    final = out.get("draft") if out and not out.get("hidden_reason") else None
    return {
        "story_id": story["story_id"], "n_articles": len(story["articles"]), "seconds": seconds, "error": error,
        "hidden": out.get("hidden_reason") if out else "erro",
        "calls": Counter(e["node"] for e in events),
        "transient": sum(1 for e in events if e.get("error") == "transient"),
        "critic_calls": len(critic_cost), "critic_seconds": sum(e["s"] for e in critic_cost),
        "rejections": rejections,
        "fallback": bool(out and out.get("critique") and not out["critique"].approved),
        "without": ({"headline": before[-1]["out"].headline, "summary": before[-1]["out"].summary} if before else None),
        "with": {"headline": final.headline, "summary": final.summary} if final else None,
    }


async def run_story(spec, story: dict, base: Llms, gate: asyncio.Semaphore) -> dict:
    events: list[dict] = []
    graph = build_story_graph(counted(base, events), critic=True)
    async with gate:
        start = time.perf_counter()
        try:
            out, error = await graph.ainvoke(new_story_state(spec, story)), None
        except Exception as e:
            out, error = None, f"{type(e).__name__}: {e}"[:200]
        seconds = time.perf_counter() - start
    return analyze(story, out, events, seconds, error)


async def critic_series(spec, days: list[date], ro, rw, concurrency: int) -> list[tuple[date, list[dict]]]:
    base, gate, result = default_llms(), asyncio.Semaphore(concurrency), []
    for day in days:
        stories = load_stories(spec, day, ro, rw)
        if stories:
            result.append((day, list(await asyncio.gather(*(run_story(spec, s, base, gate) for s in stories)))))
    return result


def critic_report(topic: str, series: list[tuple[date, list[dict]]]) -> str:
    rows = [r for _, rs in series for r in rs]
    delivered = [r for r in rows if r["with"]]
    reviewed = [r for r in delivered if r["without"]]
    calls = sum((r["calls"] for r in rows), Counter())
    total = sum(calls.values())
    critic_calls = sum(r["critic_calls"] for r in rows)
    rejected = [r for r in rows if r["rejections"]]
    changed = [r for r in reviewed if r["with"] != r["without"]]
    secs = sum(r["seconds"] for r in rows)
    critic_secs = sum(r["critic_seconds"] for r in rows)
    lines = [
        f"# Com × sem crítico — {topic}, {series[0][0] if series else '-'} a {series[-1][0] if series else '-'} — "
        f"{datetime.now():%Y-%m-%d %H:%M}",
        f"histórias: {len(rows)}; entregues: {len(delivered)}; revistas pelo crítico: {len(reviewed)}; "
        f"erros: {sum(1 for r in rows if r['error'])}; erros passageiros vistos: {sum(r['transient'] for r in rows)}",
        f"chamadas de LLM: {total} ({', '.join(f'{n} {calls[n]}' for n in NODES)})",
        f"custo do crítico: {critic_calls} chamadas (crítico + reescritas) = "
        f"+{critic_calls / (total - critic_calls) if total > critic_calls else 0:.0%} sobre o sem crítico",
        f"tempo das histórias (soma): {secs:.0f} s, dos quais {critic_secs:.0f} s no crítico e nas reescritas",
        f"reprovações do crítico: {sum(len(r['rejections']) for r in rows)} em {len(rejected)} histórias; "
        f"resumo seguro no fim: {sum(r['fallback'] for r in rows)}; texto final diferente do sem crítico: {len(changed)}",
        "",
        "## Por dia",
        *[f"- {d}: {len(rs)} histórias, {sum(1 for r in rs if r['with'])} entregues, "
          f"{sum(len(r['rejections']) for r in rs)} reprovações" for d, rs in series],
        "",
        "## Reprovações (para ler: problema real ou falso alarme?)",
    ]
    for d, rs in series:
        for r in rs:
            for j in r["rejections"]:
                lines += [f"- {d} história {r['story_id']}: {' | '.join(j['problems'])}",
                          f"    rascunho: {j['headline']} — {j['summary']}"]
            if r["rejections"] and r["with"]:
                lines.append(f"    final:    {r['with']['headline']} — {r['with']['summary']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- tempo

async def timing_day(spec, day: date, ro, rw, concurrency: int) -> dict:
    events: list[dict] = []
    graph = build_day_graph(counted(default_llms(), events))
    config = {"configurable": {"conn_ro": ro, "conn_rw": rw, "save": False}, "max_concurrency": concurrency}
    start = time.perf_counter()
    state = await graph.ainvoke(new_day_state(spec, day), config)
    return {"day": day, "concurrency": concurrency, "seconds": time.perf_counter() - start,
            "stories": len(state["stories"]), "calls": len(events),
            "transient": sum(1 for e in events if e.get("error") == "transient"),
            "errors": len(state["errors"]), "delivered": len(state["updates"])}


def timing_report(topic: str, rows: list[dict]) -> str:
    lines = [f"# Tempo do dia — {topic} — {datetime.now():%Y-%m-%d %H:%M}",
             "| dia | histórias | concorrência | tempo (s) | chamadas | 429/5xx vistos | erros | entregues |",
             "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['day']} | {r['stories']} | {r['concurrency']} | {r['seconds']:.1f} | {r['calls']} | "
              f"{r['transient']} | {r['errors']} | {r['delivered']} |" for r in rows]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["critic", "timing"])
    parser.add_argument("--topic", default="divinity")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 11, 28))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 12, 26))
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--days", type=int, default=3, help="timing: quantos dias, os com mais histórias")
    args = parser.parse_args()
    settings = DbSettings()
    with psycopg.connect(settings.conninfo("agent_ro")) as ro, psycopg.connect(settings.conninfo("agent_rw")) as rw:
        spec = load_spec(ro, args.topic)
        days = days_between(args.start, args.end)
        if args.what == "critic":
            text = critic_report(args.topic, asyncio.run(critic_series(spec, days, ro, rw, args.concurrency)))
        else:
            from tracker.story_input import stories_of_day
            busiest = sorted(days, key=lambda d: -len(stories_of_day(ro, spec.slug, d)))[:args.days]
            rows = [asyncio.run(timing_day(spec, d, ro, rw, c)) for d in sorted(busiest) for c in (1, args.concurrency)]
            text = timing_report(args.topic, rows)
    out = Path("saida") / f"t2_bench_{args.what}_{args.topic}_{datetime.now():%Y%m%d_%H%M%S}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    print(text + f"\n(gravado em {out})")


if __name__ == "__main__":
    main()
