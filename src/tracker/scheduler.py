"""A rodada diária (T4): disparada às 7h pelo timer do systemd (`deploy/systemd/`), ou à mão.

    uv run python -m tracker.scheduler            # todos os tópicos ativos
    uv run python -m tracker.scheduler --topic apex

1. Tarefas `daily_topic` "running" órfãs (o processo caiu) voltam para a fila.
2. Uma tarefa `daily_topic` por tópico ativo e data (chave única: rodar duas vezes no mesmo dia não duplica).
3. Roda a fila até esvaziar, esperando as novas tentativas, ou até o prazo (`--hours`, padrão 3).

O dia é UTC: às 7h de Brasília já são 10h UTC e o "ontem" está fechado. Log em `logs/daily_<data>.log` e no journal.
Sai com código 1 se alguma tarefa terminou em `failed`/`dead` ou ficou pendente (o systemd marca a rodada como falha).
"""

import argparse
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from core.db.settings import DbSettings
from tracker import jobs
from tracker.worker import default_runners, drain

log = logging.getLogger("tracker.scheduler")
KIND = "daily_topic"
LOGS = Path("logs")


def utc_today():
    return datetime.now(timezone.utc).date()


def enqueue_day(conn: psycopg.Connection, run_date, slugs: list[str] | None = None) -> list[jobs.Job]:
    """Uma tarefa diária por tópico ativo (ou pelos `slugs` dados). Devolve só as criadas agora."""
    rows = conn.execute("SELECT topic_id, slug FROM core.topic WHERE active AND (%s::text[] IS NULL OR slug = ANY(%s)) "
                        "ORDER BY slug", (slugs, slugs)).fetchall()
    created = [jobs.enqueue_once(conn, KIND, tid, {"slug": slug, "run_date": run_date.isoformat()}) for tid, slug in rows]
    return [j for j in created if j is not None]


def setup_logging(run_date) -> Path:
    LOGS.mkdir(exist_ok=True)
    path = LOGS / f"daily_{run_date.isoformat()}.log"
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers = [logging.FileHandler(path, encoding="utf-8"), logging.StreamHandler(sys.stderr)]
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in handlers:
        h.setFormatter(fmt)
        root.addHandler(h)
    for noisy in ("httpx", "google_genai", "langsmith", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--topic", action="append", help="só este tópico (pode repetir)")
    parser.add_argument("--hours", type=float, default=3.0, help="prazo da rodada")
    args = parser.parse_args()
    load_dotenv()
    run_date = utc_today()
    path = setup_logging(run_date)
    settings = DbSettings()
    with psycopg.connect(settings.conninfo("agent_rw"), autocommit=True) as conn:
        orphans = jobs.requeue_stale(conn, [KIND])
        created = enqueue_day(conn, run_date, args.topic)
    log.info("rodada %s: %d tarefa(s) nova(s), %d órfã(s) de volta à fila; log em %s", run_date, len(created),
             orphans, path)
    ran = drain(settings, default_runners(), [KIND], deadline=time.monotonic() + args.hours * 3600)
    with psycopg.connect(settings.conninfo("agent_rw")) as conn:
        left, _ = jobs.pending(conn, [KIND])
    final = {}
    for job in ran:
        final[job.job_id] = job  # a última passagem de cada tarefa vale
    for job in final.values():
        log.info("tarefa %s %s: %s%s", job.job_id, job.params.get("slug"), job.status,
                 f" ({job.error})" if job.error else "")
    bad = [j for j in final.values() if j.status in ("failed", "dead")]
    if bad or left:
        log.error("rodada %s terminou com %d falha(s) e %d pendente(s)", run_date, len(bad), left)
        sys.exit(1)
    log.info("rodada %s pronta", run_date)


if __name__ == "__main__":
    main()
