"""Coleta: uma busca por (fonte, termo, idioma, dia), gravada em raw.fetch. Fontes oficiais (Steam): uma requisição
por (tópico, ref) e execução, com os itens mais recentes até `until`.

Idempotente: uma janela já fechada (fim antes do horário da coleta) com resposta válida não é buscada de novo,
a menos que `force`. A janela de hoje é buscada a cada execução (ainda está aberta).
"""

import logging
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

import psycopg

from core.http.ratelimit import MultiWindowRateLimiter
from tracker.http import PoliteClient
from tracker.sources import gdelt, google_news, steam
from tracker.sources.items import SourceError
from tracker.topics import Topic

log = logging.getLogger(__name__)

SOURCES = ("google_news", "gdelt", "steam")
OFFICIAL = ("steam",)
# GDELT fora do padrão: no teste de 2026-12-26 trouxe 2 artigos contra 473 do Google, com 429 constante
# (~1,5 min por busca). Continua disponível com --source gdelt.
DEFAULT_SOURCES = ("google_news", "steam")  # steam só age em tópicos com core.topic_source


def google_client() -> PoliteClient:
    return PoliteClient(MultiWindowRateLimiter([(1, 1.5), (30, 60.0)]), backoff_base=15.0)


def gdelt_client() -> PoliteClient:
    # Documentado: 1 requisição a cada 5 s. Margem de 1 s e backoff longo, porque o 429 vem mesmo assim.
    return PoliteClient(MultiWindowRateLimiter([(1, 6.0)]), backoff_base=15.0, max_attempts=5, cooldown=5.0)


@dataclass(frozen=True)
class Window:
    day: date

    @property
    def start(self) -> datetime:
        return datetime.combine(self.day, time.min, tzinfo=timezone.utc)

    @property
    def end(self) -> datetime:
        return self.start + timedelta(days=1)


def steam_client() -> PoliteClient:
    return PoliteClient(MultiWindowRateLimiter([(1, 2.0)]), backoff_base=10.0)


def plan_windows(since: date, until: date) -> list[Window]:
    """Janelas diárias (UTC) de `since` até `until`, inclusive, da mais recente para a mais antiga."""
    if until < since:
        raise ValueError("until antes de since")
    return [Window(until - timedelta(days=i)) for i in range((until - since).days + 1)]


def request_url(source: str, topic: Topic, term: str, edition: str, window: Window) -> str:
    if source == "google_news":
        return google_news.search_url(google_news.build_query(term, topic.exclude_terms, window.day), edition)
    if source == "gdelt":
        language = google_news.language_of(edition)
        return gdelt.search_url(gdelt.build_query(term, topic.exclude_terms, language), window.start, window.end)
    raise ValueError(f"fonte desconhecida: {source}")


def validate_body(source: str, body: str, edition: str) -> int:
    """Quantos itens a resposta tem; levanta SourceError se não for um resultado válido."""
    if source == "google_news":
        return len(google_news.parse_rss(body, google_news.language_of(edition)))
    if source == "steam":
        return len(steam.parse_json(body))
    return len(gdelt.parse_json(body))


def window_done(conn: psycopg.Connection, source: str, topic_id: int, term: str, edition: str, window: Window) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM raw.fetch
        WHERE source = %s AND topic_id = %s AND term = %s AND edition = %s
          AND window_start = %s AND error IS NULL AND fetched_at >= window_end
        LIMIT 1
        """,
        (source, topic_id, term, edition, window.start),
    ).fetchone()
    return row is not None


def collect(
    conn: psycopg.Connection,
    topic: Topic,
    since: date,
    until: date,
    sources: Iterable[str] = DEFAULT_SOURCES,
    clients: dict[str, PoliteClient] | None = None,
    force: bool = False,
) -> Counter:
    """Busca todas as janelas pendentes do tópico. Cada requisição é gravada e commitada na hora."""
    clients = clients or {}
    stats: Counter = Counter()
    for source in sources:
        if source in OFFICIAL:
            stats += collect_official(conn, topic, source, until, clients.get(source))
            continue
        client = clients.get(source) or (google_client() if source == "google_news" else gdelt_client())
        for window in plan_windows(since, until):
            for edition, term in topic.queries:
                if source == "gdelt" and google_news.language_of(edition) not in gdelt.SOURCE_LANG:
                    continue
                if not force and window_done(conn, source, topic.topic_id, term, edition, window):
                    stats[f"{source}:skipped"] += 1
                    continue
                url = request_url(source, topic, term, edition, window)
                res = client.get(url)
                error = res.error if res.status == 200 or res.error else f"http {res.status}"
                if error is None and res.text is not None:
                    try:
                        stats[f"{source}:items"] += validate_body(source, res.text, edition)
                    except SourceError as exc:
                        error = str(exc)
                conn.execute(
                    """
                    INSERT INTO raw.fetch (source, topic_id, term, edition, window_start, window_end,
                                           request_url, http_status, body, error)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (source, topic.topic_id, term, edition, window.start, window.end, url,
                     res.status, res.text, error),
                )
                conn.commit()
                stats[f"{source}:{'error' if error else 'ok'}"] += 1
                if error:
                    log.warning("%s %s %s %s: %s", source, term, edition, window.day, error)
                else:
                    log.info("%s %s %s %s: ok", source, term, edition, window.day)
    return stats


def collect_official(conn: psycopg.Connection, topic: Topic, source: str, until: date,
                     client: PoliteClient | None = None) -> Counter:
    """Uma requisição por ref oficial do tópico: os itens mais recentes publicados até o fim de `until`.

    Sem janela de início (a API não tem): a janela gravada vai de 1 ano antes até `until`, só como registro.
    Repetir a coleta é seguro: o transform não duplica artigos (mesma URL)."""
    stats: Counter = Counter()
    refs = [ref for s, ref in topic.official if s == source]
    if not refs:
        return stats
    client = client or steam_client()
    end = Window(until).end
    for ref in refs:
        url = steam.news_url(ref, end)
        res = client.get(url)
        error = res.error if res.status == 200 or res.error else f"http {res.status}"
        if error is None and res.text is not None:
            try:
                stats[f"{source}:items"] += validate_body(source, res.text, steam.LANGUAGE)
            except SourceError as exc:
                error = str(exc)
        conn.execute(
            """
            INSERT INTO raw.fetch (source, topic_id, term, edition, window_start, window_end,
                                   request_url, http_status, body, error)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (source, topic.topic_id, ref, steam.LANGUAGE, end - timedelta(days=365), end, url, res.status, res.text, error),
        )
        conn.commit()
        stats[f"{source}:{'error' if error else 'ok'}"] += 1
        (log.warning if error else log.info)("%s %s até %s: %s", source, ref, until, error or "ok")
    return stats
