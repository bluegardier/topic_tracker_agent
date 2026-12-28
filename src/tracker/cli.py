"""CLI do T0: tópicos, coleta, resolução de links, download de páginas, transformação e relatório.

Exemplos:
  uv run python -m tracker.cli topic-add apex "Apex Legends" --term '"Apex Legends"' --edition pt --edition en
  uv run python -m tracker.cli topic-list
  uv run python -m tracker.cli topic-delete apex
  uv run python -m tracker.cli editions-delete --edition ja --edition zh-tw   # depois roda o transform
  uv run python -m tracker.cli run apex --since 2026-12-01 --until 2026-12-26        # tudo, na ordem
  uv run python -m tracker.cli collect apex --since 2026-12-01 --source gdelt       # GDELT é opcional
  uv run python -m tracker.cli resolve --topic apex --limit 200
  uv run python -m tracker.cli pages --limit 200
  uv run python -m tracker.cli transform [--full]
  uv run python -m tracker.cli report apex
  uv run python -m tracker.cli embed --check                 # T1: testa o modelo de embedding (GOOGLE_API_KEY)
  uv run python -m tracker.cli embed [--topic apex] [--limit 500]
  uv run python -m tracker.cli stories [--topic apex] [--rebuild]   # T1: agrupa em histórias (core.story)
  uv run python -m tracker.cli stories-report apex
"""

import argparse
import logging
from datetime import date, datetime
from pathlib import Path

import psycopg

from core.db.settings import DbSettings
from tracker.collect import DEFAULT_SOURCES, SOURCES, collect
from tracker.golden.items import golden_gn_ids
from tracker.pages import fetch_pages
from tracker.report import coverage_report
from tracker.resolve import resolve
from tracker.sources.google_news import EDITIONS
from tracker.topics import add_official_source, add_topic, delete_editions, delete_topic, expand_queries, get_topic, list_topics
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
    p.add_argument("--term", action="append", default=[], help="termo buscado em todas as edições (repita); frase entre aspas")
    p.add_argument("--edition", action="append", choices=list(EDITIONS), help="edição (repita); padrão pt e en")
    p.add_argument("--edition-term", action="append", default=[], metavar="EDICAO=TERMO",
                   help="termo só de uma edição (repita), ex.: ja=エーペックスレジェンズ")
    p.add_argument("--exclude", action="append", default=[], help="palavra excluída (repita)")
    p.add_argument("--request", help="pedido livre original")

    p = sub.add_parser("topic-source-add", help="liga uma fonte oficial ao tópico (ex.: --steam 1172470)")
    p.add_argument("slug")
    p.add_argument("--steam", required=True, metavar="APPID", help="appid da Steam (avisos oficiais da produtora)")

    sub.add_parser("topic-list", help="lista os tópicos")

    p = sub.add_parser("topic-spec-import", help="importa as fichas (TopicSpec) do arquivo de avaliação para o banco")
    p.add_argument("--file", type=Path, default=Path("evals/t2/topic_specs.toml"))

    p = sub.add_parser("topic-spec-show", help="mostra a ficha aprovada de um tópico e o que falta nela")
    p.add_argument("slug")

    p = sub.add_parser("topic-delete", help="apaga o tópico e os dados que só ele trouxe")
    p.add_argument("slug")

    p = sub.add_parser("editions-delete", help="apaga o que veio dessas edições, em todos os tópicos")
    p.add_argument("--edition", action="append", required=True, choices=list(EDITIONS))

    for name in ("collect", "run"):
        p = sub.add_parser(name, help="coleta" if name == "collect" else "coleta + transform + resolve + pages + transform")
        p.add_argument("slug")
        p.add_argument("--since", type=date.fromisoformat, required=True)
        p.add_argument("--until", type=date.fromisoformat, default=date.today())
        p.add_argument("--source", choices=SOURCES, action="append",
                       help="fonte (repita); padrão google_news + steam (só nos tópicos com fonte oficial)")
        p.add_argument("--force", action="store_true", help="busca de novo janelas já coletadas")
        if name == "run":
            p.add_argument("--resolve-limit", type=int, default=100, help="máximo de links do Google a resolver (~2,3 s cada)")
            p.add_argument("--pages-limit", type=int, default=500, help="máximo de páginas a baixar")
            p.add_argument("--no-embed", action="store_true", help="não gera embeddings nem histórias (sem GOOGLE_API_KEY)")

    p = sub.add_parser("resolve", help="resolve links do Google News (opcional, ~2,3 s por link)")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--topic", help="só artigos deste tópico")
    p.add_argument("--golden", action="store_true", help="só artigos citados nos golden sets")

    p = sub.add_parser("pages", help="baixa o HTML dos artigos pendentes")
    p.add_argument("--limit", type=int, default=500)
    p.add_argument("--topic", help="só artigos deste tópico")
    p.add_argument("--golden", action="store_true", help="só artigos citados nos golden sets")

    p = sub.add_parser("transform", help="raw -> core")
    p.add_argument("--full", action="store_true", help="reprocessa tudo a partir de raw")

    p = sub.add_parser("embed", help="T1: embeddings das manchetes (Gemini; precisa GOOGLE_API_KEY)")
    p.add_argument("--topic", help="só artigos deste tópico")
    p.add_argument("--limit", type=int)
    p.add_argument("--model", default=None, help="modelo de embedding (padrão em tracker.embed.MODEL)")
    p.add_argument("--check", action="store_true", help="só testa o modelo com um texto e mostra a dimensão")
    p.add_argument("--kind", choices=("title", "title_text"), default="title",
                   help="entrada: só manchete ou manchete + texto (só artigos com texto extraído)")

    p = sub.add_parser("stories", help="T1: agrupa artigos com embedding em histórias (incremental)")
    p.add_argument("--topic", help="só este tópico; padrão todos")
    p.add_argument("--method", default=None, help="método de tracker.stories.assign.METHODS")
    p.add_argument("--rebuild", action="store_true", help="apaga as histórias do método e refaz")

    p = sub.add_parser("stories-report", help="T1: resumo das histórias de um tópico (grava em saida/)")
    p.add_argument("slug")
    p.add_argument("--method", default=None)

    p = sub.add_parser("report", help="relatório de cobertura (grava em saida/)")
    p.add_argument("slug")

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    with connect() as conn:
        if args.cmd == "topic-add":
            edition_terms = []
            for item in args.edition_term:
                edition, sep, term = item.partition("=")
                if not sep or not term:
                    parser.error(f"--edition-term precisa de EDICAO=TERMO: {item!r}")
                edition_terms.append((edition, term))
            try:
                queries = expand_queries(args.term, args.edition or ["pt", "en"], edition_terms)
            except ValueError as exc:
                parser.error(str(exc))
            t = add_topic(conn, args.slug, args.name, queries, args.exclude, args.request)
            conn.commit()
            print(t)
        elif args.cmd == "topic-list":
            for t in list_topics(conn):
                print(f"{t.slug:12} {t.name:24} ativo={t.active} exclusões={t.exclude_terms}")
                for edition, term in t.queries:
                    print(f"{'':14}{edition:6} {term}")
                for source, ref in t.official:
                    print(f"{'':14}oficial {source} {ref}")
        elif args.cmd == "topic-source-add":
            t = add_official_source(conn, args.slug, "steam", args.steam)
            conn.commit()
            print(f"{t.slug}: fontes oficiais {t.official}")
        elif args.cmd == "topic-spec-import":
            from tracker.topic_spec import import_specs
            done = import_specs(conn, args.file)
            conn.commit()
            print(f"fichas importadas: {', '.join(done)}")
        elif args.cmd == "topic-spec-show":
            from tracker.topic_spec import gaps, load_spec
            spec = load_spec(conn, args.slug)
            print(spec.model_dump_json(indent=2))
            for g in gaps(spec):
                print(f"{'BLOQUEIA' if g.blocking else 'pergunta'} {g.field}: {g.message}")
        elif args.cmd == "topic-delete":
            counts = delete_topic(conn, args.slug)
            conn.commit()
            print(f"apagado {args.slug}: {counts}")
        elif args.cmd == "editions-delete":
            counts = delete_editions(conn, args.edition)
            conn.commit()
            print(f"apagado {args.edition}: {counts}")
            log.info("transform: %s", transform(conn))
        elif args.cmd == "collect":
            log.info("coleta: %s", dict(collect(conn, get_topic(conn, args.slug), args.since, args.until,
                                                args.source or DEFAULT_SOURCES, force=args.force)))
        elif args.cmd == "resolve":
            topic_id = get_topic(conn, args.topic).topic_id if args.topic else None
            only = golden_gn_ids() if args.golden else None
            log.info("resolve: %s", dict(resolve(conn, args.limit, topic_id, only_gn_ids=only)))
        elif args.cmd == "pages":
            topic_id = get_topic(conn, args.topic).topic_id if args.topic else None
            only = golden_gn_ids() if args.golden else None
            log.info("pages: %s", dict(fetch_pages(conn, args.limit, topic_id, only_gn_ids=only)))
        elif args.cmd == "transform":
            log.info("transform: %s", transform(conn, args.full))
        elif args.cmd == "embed":
            from core.http.ratelimit import MultiWindowRateLimiter
            from tracker import embed

            model = args.model or embed.MODEL
            embedder = embed.gemini_embedder(model)
            if args.check:
                (vec,) = embed.call_with_retry(embedder, ["Larian anuncia gameplay de Divinity na PAX East"], None, attempts=1)
                print(f"ok: modelo {model}, dimensão {len(vec)}")
                return
            topic_id = get_topic(conn, args.topic).topic_id if args.topic else None
            limiter = MultiWindowRateLimiter([(1, 1.0), (50, 60)])
            log.info("embed: %s", dict(embed.embed_articles(conn, embedder, model, kind=args.kind, topic_id=topic_id,
                                                             limit=args.limit, limiter=limiter)))
        elif args.cmd == "stories":
            from tracker.stories.assign import DEFAULT_METHOD, assign_topic

            topics = [get_topic(conn, args.topic)] if args.topic else list_topics(conn)
            for t in topics:
                log.info("stories %s: %s", t.slug, dict(assign_topic(conn, t.topic_id, args.method or DEFAULT_METHOD,
                                                                     args.rebuild)))
        elif args.cmd == "stories-report":
            from tracker.stories.assign import DEFAULT_METHOD, story_report

            text = story_report(conn, get_topic(conn, args.slug).topic_id, args.slug, args.method or DEFAULT_METHOD)
            out = Path("saida") / f"t1_historias_{args.slug}_{datetime.now():%Y%m%d_%H%M%S}.txt"
            out.parent.mkdir(exist_ok=True)
            out.write_text(text + "\n", encoding="utf-8")
            print(text + f"\n\n(gravado em {out})")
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
            if not args.no_embed:
                from core.http.ratelimit import MultiWindowRateLimiter
                from tracker import embed
                from tracker.stories.assign import assign_topic

                limiter = MultiWindowRateLimiter([(1, 1.0), (50, 60)])
                embedder = embed.gemini_embedder()
                for kind in ("title", "title_text"):
                    log.info("embed %s: %s", kind, dict(embed.embed_articles(conn, embedder, kind=kind,
                                                                             topic_id=topic.topic_id, limiter=limiter)))
                log.info("stories: %s", dict(assign_topic(conn, topic.topic_id)))
            _report(conn, args.slug)


if __name__ == "__main__":
    main()
