from datetime import date

import httpx

from core.http.ratelimit import MultiWindowRateLimiter
from tracker.collect import plan_windows
from tracker.http import PoliteClient
from tracker.pages import DomainSpacer, RobotsCache
from tracker.transform import MIN_TEXT_CHARS, extract_text


def make_client(handler, fake_clock, **kw) -> PoliteClient:
    limiter = MultiWindowRateLimiter([(100, 1.0)], clock=fake_clock, sleep=fake_clock.sleep)
    return PoliteClient(limiter, sleep=fake_clock.sleep, client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def test_retry_on_429_then_ok(fake_clock):
    calls = []

    def handler(request):
        calls.append(request.url)
        return httpx.Response(429 if len(calls) < 3 else 200, text="ok")

    res = make_client(handler, fake_clock, backoff_base=10.0).get("https://x.example/a")
    assert res.ok and len(calls) == 3
    assert sum(fake_clock.slept) >= 10.0 + 20.0  # backoff exponencial


def test_gives_up_after_max_attempts(fake_clock):
    res = make_client(lambda r: httpx.Response(503), fake_clock, max_attempts=2).get("https://x.example/a")
    assert not res.ok and res.status == 503 and res.error == "http 503"


def test_404_is_not_retried(fake_clock):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(404)

    res = make_client(handler, fake_clock).get("https://x.example/a")
    assert res.status == 404 and len(calls) == 1


def test_network_error_is_reported(fake_clock):
    def handler(request):
        raise httpx.ConnectError("sem rede")

    res = make_client(handler, fake_clock, max_attempts=2).get("https://x.example/a")
    assert res.status is None and res.error.startswith("network")


def test_too_large(fake_clock):
    res = make_client(lambda r: httpx.Response(200, text="x" * 100), fake_clock, max_bytes=10).get("https://x.example/a")
    assert res.error == "too_large"


def test_nul_bytes_are_removed(fake_clock):
    res = make_client(lambda r: httpx.Response(200, content=b"<html>a\x00b</html>"), fake_clock).get("https://x.example/a")
    assert res.text == "<html>ab</html>"


def test_robots(fake_clock):
    def handler(request):
        if request.url.host == "proibido.example":
            return httpx.Response(200, text="User-agent: *\nDisallow: /privado/\n", headers={"content-type": "text/plain"})
        if request.url.host == "fechado.example":
            return httpx.Response(403)
        return httpx.Response(404)

    robots = RobotsCache(make_client(handler, fake_clock))
    assert robots.allowed("https://livre.example/qualquer")
    assert robots.allowed("https://proibido.example/publico/a")
    assert not robots.allowed("https://proibido.example/privado/a")
    assert not robots.allowed("https://fechado.example/a")


def test_domain_spacer(fake_clock):
    spacer = DomainSpacer(3.0, clock=fake_clock, sleep=fake_clock.sleep)
    spacer.wait("a.example")
    spacer.wait("b.example")
    assert fake_clock.slept == []
    fake_clock.now += 1.0
    spacer.wait("a.example")
    assert fake_clock.slept == [2.0]


def test_plan_windows_newest_first():
    w = plan_windows(date(2026, 12, 1), date(2026, 12, 3))
    assert [x.day for x in w] == [date(2026, 12, 3), date(2026, 12, 2), date(2026, 12, 1)]
    assert (w[0].end - w[0].start).days == 1


def test_extract_text_statuses():
    assert extract_text(None, "https://x.example", None, "robots").status == "blocked_robots"
    assert extract_text(None, "https://x.example", 200, "not_html").status == "not_html"
    assert extract_text(None, "https://x.example", None, "network: timeout").status == "network"
    assert extract_text("<html></html>", "https://x.example", 404, None).status == "http_error"
    assert extract_text("<html><body><p>curto</p></body></html>", "https://x.example", 200, None).status == "empty"

    paragraph = "O reality exemplo anunciou hoje a data de estreia da nova temporada, com elenco renovado. "
    html = (
        "<html><head><meta property='article:published_time' content='2026-12-11T08:00:00Z'></head><body><article>"
        + "".join(f"<p>{paragraph}{i}</p>" for i in range(8))
        + "</article></body></html>"
    )
    ex = extract_text(html, "https://x.example/materia", 200, None)
    assert ex.status == "ok" and len(ex.text) >= MIN_TEXT_CHARS
    assert ex.page_date == date(2026, 12, 11)
