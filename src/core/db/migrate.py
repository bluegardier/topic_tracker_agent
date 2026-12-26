"""Runner de migrations em SQL puro.

- db/migrations/NNNN_*.sql: versionadas, aplicadas uma vez, registradas em public.schema_migrations.
- db/transform/*.sql: repetíveis (CREATE OR REPLACE), reaplicadas em toda execução.
- Ao final, aplica as senhas dos roles da aplicação a partir do .env.

Uso: uv run python -m core.db.migrate [--db-dir db]
"""

import argparse
import hashlib
import logging
from pathlib import Path

import psycopg
from psycopg import sql

from core.db.settings import DbSettings

log = logging.getLogger("migrate")

APP_ROLES = ("ingestor_rw", "agent_ro", "agent_rw")


def _checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def migrate(db_dir: Path, settings: DbSettings) -> list[str]:
    applied_now: list[str] = []
    with psycopg.connect(settings.conninfo("admin"), autocommit=True) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS public.schema_migrations (
                version     text PRIMARY KEY,
                checksum    text NOT NULL,
                applied_at  timestamptz NOT NULL DEFAULT now()
            )
            """
        )
        applied = dict(conn.execute("SELECT version, checksum FROM public.schema_migrations").fetchall())

        for path in sorted((db_dir / "migrations").glob("*.sql")):
            version = path.stem
            checksum = _checksum(path)
            if version in applied:
                if applied[version] != checksum:
                    log.warning("%s mudou depois de aplicada: crie uma migration nova em vez de editar", version)
                continue
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute(
                    "INSERT INTO public.schema_migrations (version, checksum) VALUES (%s, %s)",
                    (version, checksum),
                )
            applied_now.append(version)
            log.info("aplicada %s", version)

        for path in sorted((db_dir / "transform").glob("*.sql")):
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
            log.info("repetível %s", path.name)

        secrets = {"ingestor_rw": settings.ingestor_password, "agent_ro": settings.agent_ro_password,
                   "agent_rw": settings.agent_rw_password}
        for role in APP_ROLES:
            conn.execute(
                sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(secrets[role].get_secret_value())
                )
            )
    return applied_now


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db-dir", type=Path, default=Path("db"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    applied = migrate(args.db_dir, DbSettings())
    log.info("ok: %d migration(s) nova(s)", len(applied))


if __name__ == "__main__":
    main()
