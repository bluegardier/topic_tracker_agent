"""Fixtures compartilhadas pelos testes."""

import psycopg
import pytest


@pytest.fixture(scope="module")
def db_available():
    """Pula o teste se o Postgres local (role agent_ro) não responder."""
    from core.db.settings import DbSettings

    try:
        psycopg.connect(DbSettings().conninfo("agent_ro"), connect_timeout=3).close()
    except (psycopg.OperationalError, ValueError) as exc:
        pytest.skip(f"Postgres indisponível: {exc}")


class FakeClock:
    """Relógio falso: sleep() avança o tempo na hora, sem esperar de verdade."""

    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()
