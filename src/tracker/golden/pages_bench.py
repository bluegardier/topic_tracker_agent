"""Páginas por minuto antes × depois do T4: o mesmo lote de URLs (já baixadas, de vários sites) com 1 thread e com
`WORKERS` threads. Não grava nada; baixa de novo, com a mesma cortesia (robots.txt, 3 s por site, limite global).

Uso: uv run python -m tracker.golden.pages_bench --n 60
"""

import argparse
import time
from collections import Counter

import psycopg

from core.db.settings import DbSettings
from tracker.pages import WORKERS, fetch_urls, pages_client
from tracker.urls import domain_of


def sample(conn: psycopg.Connection, n: int) -> list[str]:
    """As `n` páginas mais recentes baixadas com sucesso (a mistura de sites é a do uso real)."""
    return [r[0] for r in conn.execute(
        "SELECT url FROM raw.page WHERE http_status = 200 AND error IS NULL ORDER BY fetched_at DESC LIMIT %s", (n,))]


def measure(urls: list[str], workers: int) -> dict:
    start = time.perf_counter()
    rows = list(fetch_urls(urls, pages_client(), workers=workers))
    seconds = time.perf_counter() - start
    return {"workers": workers, "pages": len(rows), "seconds": round(seconds, 1),
            "pages_per_min": round(len(rows) / seconds * 60, 1), "status": dict(Counter(r[5] or r[2] for r in rows))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n", type=int, default=60)
    args = parser.parse_args()
    with psycopg.connect(DbSettings().conninfo("ingestor_rw")) as conn:
        urls = sample(conn, args.n)
    print(f"{len(urls)} URLs de {len({domain_of(u) for u in urls})} sites")
    for workers in (1, WORKERS):
        print(measure(urls, workers))


if __name__ == "__main__":
    main()
