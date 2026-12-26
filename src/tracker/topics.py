"""Tópicos acompanhados (core.topic). No T0 são criados à mão pela CLI."""

from dataclasses import dataclass

import psycopg
from psycopg.rows import class_row


@dataclass
class Topic:
    topic_id: int
    slug: str
    name: str
    request: str | None
    search_terms: list[str]
    exclude_terms: list[str]
    languages: list[str]
    active: bool


def add_topic(
    conn: psycopg.Connection,
    slug: str,
    name: str,
    search_terms: list[str],
    exclude_terms: list[str] | None = None,
    languages: list[str] | None = None,
    request: str | None = None,
) -> Topic:
    """Cria o tópico ou atualiza a configuração dele se o slug já existe."""
    with conn.cursor(row_factory=class_row(Topic)) as cur:
        cur.execute(
            """
            INSERT INTO core.topic (slug, name, request, search_terms, exclude_terms, languages)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (slug) DO UPDATE SET
                name = EXCLUDED.name, request = EXCLUDED.request, search_terms = EXCLUDED.search_terms,
                exclude_terms = EXCLUDED.exclude_terms, languages = EXCLUDED.languages
            RETURNING topic_id, slug, name, request, search_terms, exclude_terms, languages, active
            """,
            (slug, name, request, search_terms, exclude_terms or [], languages or ["pt", "en"]),
        )
        return cur.fetchone()


def list_topics(conn: psycopg.Connection, active_only: bool = False) -> list[Topic]:
    with conn.cursor(row_factory=class_row(Topic)) as cur:
        cur.execute(
            """
            SELECT topic_id, slug, name, request, search_terms, exclude_terms, languages, active
            FROM core.topic WHERE active OR NOT %s ORDER BY slug
            """,
            (active_only,),
        )
        return cur.fetchall()


def get_topic(conn: psycopg.Connection, slug: str) -> Topic:
    for t in list_topics(conn):
        if t.slug == slug:
            return t
    raise LookupError(f"tópico não encontrado: {slug}")
