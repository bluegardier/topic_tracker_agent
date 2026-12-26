"""CLI do T0: tópicos, coleta, resolução de links, download de páginas, transformação e relatório.

Exemplos:
  uv run python -m tracker.cli topic-add gta6 "GTA 6" --term '"GTA 6"' --term '"Grand Theft Auto VI"'
  uv run python -m tracker.cli topic-list
  uv run python -m tracker.cli run gta6 --since 2026-12-01 --until 2026-12-26        # tudo, na ordem
  uv run python -m tracker.cli collect gta6 --since 2026-12-01 --until 2026-12-26 --source gdelt   # GDELT é opcional
  uv run python -m tracker.cli resolve --topic gta6 --limit 200
  uv run python -m tracker.cli pages --limit 200
  uv run python -m tracker.cli transform [--full]
  uv run python -m tracker.cli report gta6
"""

import argparse
import logging
from datetime import date, datetime
from pathlib import Path

import psycopg

from core.db.settings import DbSettings
from tracker.collect import DEFAULT_SOURCES, SOURCES, collect
from tracker.pages import fetch_pages
from tracker.report import coverage_report
from tracker.resolve import resolve
from tracker.topics import add_topic, get_topic, list_topics
from tracker.transform import transform

log = logging.getLogger("tracker")


def connect() -> psycopg.Connection:
    return psycopg.connect(DbSettings().conninfo("ingestor_rw"))


def _report(conn: psycopg.Connection, slug: str) -> None:
    text = coverage_report(conn, get_topic(conn, slug))
    out = Path("saida") / f"t0_cobertura_{slug}_{datetime.now():%Y%m%d_%H%M%S}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\n(gravado em {out})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("topic-add", help="cria ou atualiza um tópico")
    p.add_argument("slug")
    p.add_argument("name")
    p.add_argument("--term", action="append", required=True, help="termo de busca (repita); frase entre aspas")
    p.add_argument("--exclude", action="append", default=[], help="palavra excluída (repita)")
    p.add_argument("--lang", action="append", choices=["pt", "en"], help="idioma (repita); padrão pt e en")
    p.add_argument("--request", help="pedido livre original")

    sub.add_parser("topic-list", help="lista os tópicos")

    for name in ("collect", "run"):
        p = sub.add_parser(name, help="coleta" if name == "collect" else "coleta + transform + resolve + pages + transform")
        p.add_argument("slug")
        p.add_argument("--since", type=date.fromisoformat, required=True)
        p.add_argument("--until", type=date.fromisoformat, default=date.today())
        p.add_argument("--source", choices=SOURCES, action="append", help="fonte (repita); padrão só google_news")
        p.add_argument("--force", action="store_true", help="busca de novo janelas já coletadas")
        if name == "run":
            p.add_argument("--resolve-limit", type=int, default=100, help="máximo de links do Google a resolver (~2,3 s cada)")
            p.add_argument("--pages-limit", type=int, default=500, help="máximo de páginas a baixar")

    p = sub.add_parser("resolve", help="resolve links do Google News (opcional, ~2,3 s por link)")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--topic", help="só artigos deste tópico")

    p = sub.add_parser("pages", help="baixa o HTML dos artigos pendentes")
    p.add_argument("--limit", type=int, default=500)
    p.add_argument("--topic", help="só artigos deste tópico")

    p = sub.add_parser("transform", help="raw -> core")
    p.add_argument("--full", action="store_true", help="reprocessa tudo a partir de raw")

    p = sub.add_parser("report", help="relatório de cobertura (grava em saida/)")
    p.add_argument("slug")

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    with connect() as conn:
        if args.cmd == "topic-add":
            t = add_topic(conn, args.slug, args.name, args.term, args.exclude, args.lang, args.request)
            conn.commit()
            print(t)
        elif args.cmd == "topic-list":
            for t in list_topics(conn):
                print(f"{t.slug:20} {t.name:30} termos={t.search_terms} idiomas={t.languages} ativo={t.active}")
        elif args.cmd == "collect":
            log.info("coleta: %s", dict(collect(conn, get_topic(conn, args.slug), args.since, args.until,
                                                args.source or DEFAULT_SOURCES, force=args.force)))
        elif args.cmd == "resolve":
            topic_id = get_topic(conn, args.topic).topic_id if args.topic else None
            log.info("resolve: %s", dict(resolve(conn, args.limit, topic_id)))
        elif args.cmd == "pages":
            topic_id = get_topic(conn, args.topic).topic_id if args.topic else None
            log.info("pages: %s", dict(fetch_pages(conn, args.limit, topic_id)))
        elif args.cmd == "transform":
            log.info("transform: %s", transform(conn, args.full))
        elif args.cmd == "report":
            _report(conn, args.slug)
        elif args.cmd == "run":
            topic = get_topic(conn, args.slug)
            log.info("coleta: %s", dict(collect(conn, topic, args.since, args.until, args.source or DEFAULT_SOURCES,
                                                force=args.force)))
            log.info("transform: %s", transform(conn))
            log.info("resolve: %s", dict(resolve(conn, args.resolve_limit, topic.topic_id)))
            log.info("transform: %s", transform(conn))
            log.info("pages: %s", dict(fetch_pages(conn, args.pages_limit, topic.topic_id)))
            log.info("transform: %s", transform(conn))
            _report(conn, args.slug)


if __name__ == "__main__":
    main()
