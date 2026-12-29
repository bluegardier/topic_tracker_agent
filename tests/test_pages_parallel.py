"""T4: páginas de sites diferentes ao mesmo tempo, mantendo a pausa e "uma por vez" dentro de cada site."""

import threading
import time
from collections import defaultdict

from tracker.pages import fetch_urls
from tracker.urls import domain_of

URLS = [f"https://site{d}.example/p{i}" for d in range(6) for i in range(2)]


def recorder(delay: float = 0.1, fail: str | None = None):
    spans: dict[str, list[tuple[float, float]]] = defaultdict(list)
    lock = threading.Lock()

    def fetch(client, robots, url):
        start = time.monotonic()
        if url == fail:
            raise RuntimeError("conexão caiu")
        time.sleep(delay)
        with lock:
            spans[domain_of(url)].append((start, time.monotonic()))
        return (url, url, 200, "text/html", "<html></html>", None)

    return fetch, spans


def run(workers: int, pause: float = 0.05, **kw):
    fetch, spans = recorder(**kw)
    start = time.monotonic()
    rows = list(fetch_urls(URLS, client=None, per_domain_seconds=pause, workers=workers, fetch=fetch))
    return rows, spans, time.monotonic() - start


def test_parallel_across_sites_is_faster_and_returns_every_url():
    rows_1, _, serial = run(workers=1)
    rows_6, _, parallel = run(workers=6)
    assert sorted(r[0] for r in rows_1) == sorted(URLS) == sorted(r[0] for r in rows_6)
    assert serial >= 12 * 0.1 and parallel < serial / 2.5  # 6 sites × 2 páginas: ~0,25 s × ~1,3 s


def test_same_site_never_overlaps_and_keeps_pause():
    _, spans, _ = run(workers=6, pause=0.15)
    for domain, items in spans.items():
        (s1, e1), (s2, _) = sorted(items)
        assert s2 >= e1 and s2 - s1 >= 0.15, domain  # uma por vez, e a pausa conta do início da anterior


def test_failure_becomes_error_row_and_others_continue():
    rows, _, _ = run(workers=3, fail=URLS[0])
    by_url = {r[0]: r for r in rows}
    assert len(rows) == len(URLS) and "conexão caiu" in by_url[URLS[0]][5]
    assert all(r[5] is None for u, r in by_url.items() if u != URLS[0])
