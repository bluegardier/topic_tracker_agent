"""Baixa o HTML dos artigos com texto pendente e grava em raw.page. A extração do texto fica no transform.

Educação com os sites: respeita o robots.txt (cache por host), espera `per_domain_seconds` entre duas páginas do
mesmo domínio e limita o total por segundo. Paywall não é contornado: vira texto vazio ou curto (`empty`).

T4: vários sites ao mesmo tempo (`WORKERS` threads, uma por domínio), mantendo a pausa por site. Antes, ~27
páginas/min com tudo em fila; o tempo era quase todo espera de rede de sites diferentes.
"""

import logging
import queue
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import psycopg

from core.http.ratelimit import MultiWindowRateLimiter
from tracker.http import PoliteClient
from tracker.urls import domain_of

log = logging.getLogger(__name__)

ROBOTS_AGENT = "topic_tracker_agent"
WORKERS = 6  # sites baixados ao mesmo tempo (T4); dentro de um site, sempre um por vez


def pages_client() -> PoliteClient:
    return PoliteClient(MultiWindowRateLimiter([(2, 1.0)]), max_attempts=2, backoff_base=5.0, timeout=15.0)


class RobotsCache:
    """robots.txt por esquema+host. 404 = tudo liberado; 401/403 = tudo proibido; erro de rede = liberado."""

    def __init__(self, client: PoliteClient) -> None:
        self._client = client
        self._cache: dict[str, RobotFileParser] = {}
        self._lock = threading.Lock()  # várias threads de páginas (T4)

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        with self._lock:
            known = self._cache.get(base)
        if known is None:
            rp = RobotFileParser()
            res = self._client.get(f"{base}/robots.txt")
            if res.status in (401, 403):
                rp.disallow_all = True
            elif res.status == 200 and res.text and "html" not in (res.content_type or ""):
                rp.parse(res.text.splitlines())
            else:
                rp.allow_all = True
            with self._lock:
                known = self._cache.setdefault(base, rp)
        return known.can_fetch(ROBOTS_AGENT, url)


class DomainSpacer:
    """Garante um intervalo mínimo entre duas requisições ao mesmo domínio."""

    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._seconds = seconds
        self._last: dict[str, float] = {}
        self._clock = clock
        self._sleep = sleep

    def wait(self, domain: str) -> None:
        last = self._last.get(domain)
        if last is not None:
            remaining = self._seconds - (self._clock() - last)
            if remaining > 0:
                self._sleep(remaining)
        self._last[domain] = self._clock()


def pending_articles(conn: psycopg.Connection, limit: int, topic_id: int | None = None,
                     only_gn_ids: list[str] | None = None) -> list[tuple[int, str]]:
    return conn.execute(
        """
        SELECT a.article_id, a.url
        FROM core.article a
        WHERE a.text_status = 'pending' AND a.canonical_url IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM raw.page p WHERE p.url = a.url)
          AND (%(topic)s::int IS NULL OR EXISTS (
                SELECT 1 FROM core.article_sighting s WHERE s.article_id = a.article_id AND s.topic_id = %(topic)s))
          AND (%(only)s::text[] IS NULL OR a.gn_id = ANY(%(only)s))
        ORDER BY a.first_seen_at DESC
        LIMIT %(limit)s
        """,
        {"topic": topic_id, "limit": limit, "only": only_gn_ids},
    ).fetchall()


PageRow = tuple[str, str | None, int | None, str | None, str | None, str | None]  # url, final, status, tipo, html, erro


def fetch_one(client: PoliteClient, robots: RobotsCache, url: str) -> PageRow:
    if not robots.allowed(url):
        return (url, None, None, None, None, "robots")
    res = client.get(url)
    is_html = "html" in (res.content_type or "")
    error = res.error or (None if is_html or res.status != 200 else "not_html")
    return (url, res.final_url, res.status, res.content_type, res.text if is_html else None, error)


def fetch_urls(urls: list[str], client: PoliteClient, per_domain_seconds: float = 3.0, workers: int = WORKERS,
               fetch: Callable[[PoliteClient, RobotsCache, str], PageRow] = fetch_one) -> Iterator[PageRow]:
    """Baixa as URLs, `workers` sites ao mesmo tempo (T4), e devolve cada linha assim que chega.

    Cada thread cuida de um domínio inteiro: dentro dele, uma página por vez com `per_domain_seconds` de pausa, como
    antes. A cortesia por site não muda; o que muda é não esperar a rede de um site para começar outro. O limite
    global por segundo (`pages_client`) continua valendo para todas as threads juntas (o limitador tem trava).
    Domínios com mais páginas começam primeiro, para o último a terminar não ser um site grande.
    """
    robots = RobotsCache(client)
    by_domain: dict[str, list[str]] = defaultdict(list)
    for url in urls:
        by_domain[domain_of(url)].append(url)
    results: queue.Queue[PageRow] = queue.Queue()

    def work(domain: str, items: list[str]) -> None:
        spacer = DomainSpacer(per_domain_seconds)
        for url in items:
            spacer.wait(domain)
            try:
                results.put(fetch(client, robots, url))
            except Exception as exc:  # uma linha por URL, sempre: quem lê a fila conta com isso
                log.exception("página %s", url)
                results.put((url, None, None, None, None, f"{type(exc).__name__}: {exc}"[:200]))

    with ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="pages") as pool:
        for domain, items in sorted(by_domain.items(), key=lambda kv: -len(kv[1])):
            pool.submit(work, domain, items)
        for _ in range(len(urls)):
            yield results.get()


def fetch_pages(
    conn: psycopg.Connection,
    limit: int = 500,
    topic_id: int | None = None,
    client: PoliteClient | None = None,
    per_domain_seconds: float = 3.0,
    only_gn_ids: list[str] | None = None,
    workers: int = WORKERS,
) -> Counter:
    """Baixa as páginas pendentes e grava em raw.page. Só esta thread usa a conexão (as threads só baixam)."""
    client = client or pages_client()
    stats: Counter = Counter()
    todo = pending_articles(conn, limit, topic_id, only_gn_ids)
    log.info("%d página(s) para baixar, %d site(s) ao mesmo tempo", len(todo), workers)
    for i, row in enumerate(fetch_urls([url for _, url in todo], client, per_domain_seconds, workers), 1):
        conn.execute(
            "INSERT INTO raw.page (url, final_url, http_status, content_type, html, error) VALUES (%s, %s, %s, %s, %s, %s)",
            row,
        )
        conn.commit()
        stats[row[5] or f"http {row[2]}"] += 1
        if i % 50 == 0:
            log.info("%d/%d páginas (%s)", i, len(todo), dict(stats))
    return stats
