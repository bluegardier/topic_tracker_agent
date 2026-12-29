"""Roda o grafo do dia para um tópico e imprime o resumo do dia (o que o usuário receberia).

A ficha do tópico vem do banco (`core.topic`, aprovada); sem ficha aprovada, o tópico é recusado.
Os tópicos do T0 receberam a ficha com `tracker.cli topic-spec-import`.
Sem `--save`, nada é gravado: dá para rodar quantas vezes quiser. Com `--save`, as entregas vão para
`agent.delivery` e viram a linha do tempo dos dias seguintes (rode os dias em ordem).

Uso:
  uv run python -m tracker.daily --topic divinity --day 2026-12-14
  uv run python -m tracker.daily --topic divinity --day 2026-12-14 --save
  uv run python -m tracker.daily --topic divinity --day 2026-12-14 --no-critic   # comparação com × sem crítico
"""

import argparse
import asyncio
import logging
import time
from datetime import date, datetime
from pathlib import Path

import psycopg

from core.db.settings import DbSettings
from tracker.graph import MAX_CONCURRENCY, build_day_graph, new_day_state, render_digest
from tracker.node_errors import PermanentError
from tracker.topic_spec import load_spec


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--day", required=True, type=date.fromisoformat)
    parser.add_argument("--save", action="store_true", help="grava as entregas (linha do tempo dos dias seguintes)")
    parser.add_argument("--no-critic", action="store_true", help="desliga o crítico LLM (as regras em código ficam)")
    parser.add_argument("--concurrency", type=int, default=MAX_CONCURRENCY)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "google_genai", "langsmith"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    settings = DbSettings()
    with psycopg.connect(settings.conninfo("agent_ro")) as ro, psycopg.connect(settings.conninfo("agent_rw")) as rw:
        try:
            spec = load_spec(ro, args.topic)
        except LookupError as e:
            raise SystemExit(str(e)) from None
        graph = build_day_graph(critic=not args.no_critic)
        config = {"configurable": {"conn_ro": ro, "conn_rw": rw, "save": args.save},
                  "max_concurrency": args.concurrency, "run_name": f"dia {args.topic} {args.day}"}
        start = time.perf_counter()
        try:
            state = asyncio.run(graph.ainvoke(new_day_state(spec, args.day), config))
        except PermanentError as e:  # chave inválida, modelo inexistente, lacuna errada no prompt: nada foi gravado
            raise SystemExit(f"dia interrompido, nada gravado: {e}") from None
        elapsed = time.perf_counter() - start
    text = render_digest(state) + f"\n\n({len(state['stories'])} histórias em {elapsed:.1f} s"
    text += ", gravado)" if args.save else ", não gravado)"
    out = Path("saida") / f"t2_dia_{args.topic}_{args.day}_{datetime.now():%Y%m%d_%H%M%S}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    print(text + f"\n(gravado em {out})")


if __name__ == "__main__":
    main()
