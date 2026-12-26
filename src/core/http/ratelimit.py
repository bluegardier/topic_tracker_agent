"""Rate limiter síncrono com várias janelas deslizantes (ex.: 20 req/1s e 100 req/120s).

Genérico: não sabe nada de Riot. Um 429 com Retry-After vira uma pausa global via penalize().
Para vários processos/workers, trocar por um limitador central (Redis) no estágio de ingestão assíncrona.
"""

import threading
import time
from collections import deque
from collections.abc import Callable, Iterable


class MultiWindowRateLimiter:
    def __init__(
        self,
        windows: Iterable[tuple[int, float]],
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._windows = [(limit, period, deque()) for limit, period in windows]
        if not self._windows:
            raise ValueError("informe ao menos uma janela (limite, segundos)")
        self._clock = clock
        self._sleep = sleep
        self._blocked_until = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        """Bloqueia até que uma chamada caiba em todas as janelas e a registra."""
        while True:
            with self._lock:
                now = self._clock()
                wait = max(0.0, self._blocked_until - now)
                for limit, period, calls in self._windows:
                    while calls and calls[0] <= now - period:
                        calls.popleft()
                    if len(calls) >= limit:
                        wait = max(wait, calls[0] + period - now)
                if wait <= 0:
                    for _, _, calls in self._windows:
                        calls.append(now)
                    return
            self._sleep(wait)

    def penalize(self, seconds: float) -> None:
        """Pausa todas as chamadas por `seconds` (ex.: Retry-After de um 429)."""
        with self._lock:
            self._blocked_until = max(self._blocked_until, self._clock() + seconds)
