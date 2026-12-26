"""Cliente HTTP compartilhado pelos coletores: User-Agent genérico, rate limit por fonte e retry com backoff.

Nenhum dado pessoal vai no User-Agent. Erros de rede e status HTTP não levantam exceção: o resultado volta em
`HttpResult`, porque o chamador grava a tentativa em raw (inclusive a falha).
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from core.http.ratelimit import MultiWindowRateLimiter

log = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; topic_tracker_agent/0.1; personal news reader)"
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


@dataclass
class HttpResult:
    url: str
    status: int | None
    text: str | None
    final_url: str | None = None
    content_type: str | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == 200 and self.error is None


class PoliteClient:
    """GET/POST com limitador, retry exponencial em 429/5xx e limite de tamanho da resposta."""

    def __init__(
        self,
        limiter: MultiWindowRateLimiter,
        *,
        max_attempts: int = 4,
        backoff_base: float = 5.0,
        timeout: float = 20.0,
        max_bytes: int = 5_000_000,
        cooldown: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
        client: httpx.Client | None = None,
    ) -> None:
        self._limiter = limiter
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base
        self._max_bytes = max_bytes
        self._cooldown = cooldown
        self._sleep = sleep
        self._client = client or httpx.Client(
            headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True
        )

    def request(self, method: str, url: str, **kwargs) -> HttpResult:
        last = HttpResult(url=url, status=None, text=None, error="network: nenhuma tentativa")
        for attempt in range(1, self._max_attempts + 1):
            self._limiter.acquire()
            try:
                with self._client.stream(method, url, **kwargs) as resp:
                    body = bytearray()
                    for chunk in resp.iter_bytes():
                        body.extend(chunk)
                        if len(body) > self._max_bytes:
                            return HttpResult(url, resp.status_code, None, str(resp.url),
                                              resp.headers.get("content-type"), "too_large")
                    # NUL (0x00) aparece em páginas mal formadas e o Postgres recusa em campo text.
                    text = body.decode(resp.encoding or "utf-8", errors="replace").replace("\x00", "")
                    last = HttpResult(url, resp.status_code, text, str(resp.url), resp.headers.get("content-type"))
            except httpx.HTTPError as exc:
                last = HttpResult(url, None, None, error=f"network: {type(exc).__name__}: {exc}")
            if self._cooldown:
                self._limiter.penalize(self._cooldown)
            if last.status not in RETRY_STATUS and last.status is not None:
                return last
            if attempt < self._max_attempts:
                wait = self._backoff_base * 2 ** (attempt - 1)
                log.warning("%s em %s (tentativa %d/%d); esperando %.0fs",
                            last.status or last.error, url, attempt, self._max_attempts, wait)
                self._limiter.penalize(wait)
        if last.status is not None and last.error is None and last.status != 200:
            last.error = f"http {last.status}"
        return last

    def get(self, url: str, **kwargs) -> HttpResult:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> HttpResult:
        return self.request("POST", url, **kwargs)

    def close(self) -> None:
        self._client.close()
