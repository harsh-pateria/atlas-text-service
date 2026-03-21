"""Shared fixtures for unit and integration tests.

Integration tests use testcontainers-python to spin up real PostgreSQL and
Redis containers. This requires Docker to be running.

pytest-asyncio 1.x notes:
- No custom event_loop fixture (removed in 1.x).
- asyncio_default_fixture_loop_scope = "session" in pyproject.toml ensures
  all async fixtures share the session event loop.
- Session-scoped async fixtures use loop_scope="session" explicitly.
- Sync testcontainers fixtures (postgres_url, redis_url) are preferred over
  async — testcontainers manages its own internal threads.

DB isolation per test:
- Each test gets a function-scoped db_connection that opens an outer
  transaction and rolls it back on teardown.
- The overridden get_db_session creates sessions bound to that connection
  with join_transaction_mode="create_savepoint" so session.commit() becomes
  a SAVEPOINT release (not a real COMMIT), keeping all writes in the outer
  transaction that is rolled back after each test.
"""

import asyncio
from collections.abc import AsyncGenerator

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.domain.entities import DictionaryEntry, Paragraph, WordDefinition
from src.domain.interfaces import CachePort, DictionaryPort, TextFetcherPort


# ---------------------------------------------------------------------------
# Rate-limit isolation — disable per-IP counters for all tests.
# All integration tests originate from 127.0.0.1, so without this they share
# the same rate-limit window across test cases and trip the limit mid-session.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def disable_rate_limits():
    """Disable slowapi rate limiting for the duration of each test.

    All integration tests originate from 127.0.0.1, so without this they share
    the same rate-limit window and trip the limit mid-session.
    """
    from src.api.limiter import limiter

    limiter.enabled = False
    yield
    limiter.enabled = True


# ---------------------------------------------------------------------------
# Fake implementations for unit tests
# ---------------------------------------------------------------------------


class FakeTextFetcher(TextFetcherPort):
    def __init__(self, text: str = "alpha bravo charlie delta echo " * 50) -> None:
        self._text = text

    async def fetch_paragraph(self) -> str:
        return self._text


class FailingTextFetcher(TextFetcherPort):
    """Simulates a permanently unavailable upstream text service."""

    async def fetch_paragraph(self) -> str:
        from src.domain.entities import ExternalServiceUnavailableError

        raise ExternalServiceUnavailableError(
            "metaphorpsum", "connection refused (test simulation)"
        )


class FakeDictionaryClient(DictionaryPort):
    def __init__(self, entries: dict[str, DictionaryEntry | None] | None = None) -> None:
        self._entries = entries or {}

    async def get_definition(self, word: str) -> DictionaryEntry | None:
        return self._entries.get(word)


class FakeCache(CachePort):
    def __init__(self, available: bool = True) -> None:
        self._store: dict[str, str] = {}
        self._available = available

    async def get(self, key: str) -> str | None:
        return self._store.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._store[key] = value

    async def is_available(self) -> bool:
        return self._available


@pytest.fixture
def fake_text_fetcher() -> FakeTextFetcher:
    return FakeTextFetcher()


@pytest.fixture
def fake_dictionary_client() -> FakeDictionaryClient:
    sample_entry = DictionaryEntry(
        word="alpha",
        phonetic="/ˈælfə/",
        definitions=[
            WordDefinition(
                part_of_speech="noun",
                definition="The first letter of the Greek alphabet.",
                example="Alpha is often used to denote the first in a series.",
            )
        ],
    )
    return FakeDictionaryClient({"alpha": sample_entry})


@pytest.fixture
def fake_cache() -> FakeCache:
    return FakeCache(available=True)


@pytest.fixture
def fake_cache_unavailable() -> FakeCache:
    return FakeCache(available=False)


# ---------------------------------------------------------------------------
# Integration test fixtures — testcontainers (sync, session-scoped)
# Kept synchronous: testcontainers works best without async wrappers.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def postgres_url() -> str:
    """Start a real PostgreSQL container and return its asyncpg URL."""
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgres:16") as pg:
        url = pg.get_connection_url().replace("psycopg2", "asyncpg")
        yield url


@pytest.fixture(scope="session")
def redis_url() -> str:
    """Start a real Redis container and return its connection URL."""
    from testcontainers.redis import RedisContainer

    with RedisContainer("redis:7") as redis:
        host = redis.get_container_host_ip()
        port = redis.get_exposed_port(6379)
        yield f"redis://{host}:{port}/0"


# ---------------------------------------------------------------------------
# Session-scoped async engine — run Alembic migrations once per session.
# loop_scope="session" is required in pytest-asyncio 1.x for non-function-
# scoped async fixtures.
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def test_engine(postgres_url: str):
    """Create async engine and run Alembic migrations once per test session."""
    import os

    from alembic import command
    from alembic.config import Config

    # Set env var so any module-level settings reads get the correct URL.
    os.environ["DATABASE_URL"] = postgres_url

    alembic_cfg = Config("alembic.ini")
    # Pass URL directly — env.py checks this before falling back to settings.
    alembic_cfg.set_main_option("sqlalchemy.url", postgres_url)

    # Run Alembic in a thread to avoid blocking the event loop.
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, command.upgrade, alembic_cfg, "head")

    engine = create_async_engine(postgres_url, pool_pre_ping=True)
    yield engine
    await engine.dispose()


# ---------------------------------------------------------------------------
# Per-test DB connection with outer transaction (never committed).
# All writes are rolled back on teardown — gives clean state per test.
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def db_connection(test_engine) -> AsyncGenerator[AsyncConnection, None]:
    """Open one connection, begin an outer transaction, yield, then rollback."""
    async with test_engine.connect() as conn:
        await conn.begin()
        yield conn
        await conn.rollback()


# ---------------------------------------------------------------------------
# Per-test FastAPI app with dependency overrides
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def integration_app(db_connection: AsyncConnection, redis_url: str):
    """
    FastAPI app wired to test containers.

    - DB: get_db_session overridden with a session bound to db_connection.
      join_transaction_mode="create_savepoint" ensures session.commit() issues
      RELEASE SAVEPOINT rather than a real COMMIT, so all writes stay inside
      the outer transaction that db_connection rolls back after the test.
    - Redis: app.state.redis_cache points at the testcontainers Redis.
    - Text fetcher: app.state.text_fetcher is a FakeTextFetcher (no external HTTP).
    - Dictionary client: app.state.dictionary_client is a real DictionaryApiClient
      (real API calls; graceful degradation if dictionaryapi.dev is unreachable).

    app.state is set manually because ASGITransport does not trigger the
    FastAPI lifespan context manager.
    """
    from main import create_app
    from src.api.dependencies import get_db_session
    from src.infrastructure.cache.redis_client import RedisCache
    from src.infrastructure.external.dictionary_client import DictionaryApiClient

    application = create_app()

    # Session factory bound to the outer-transaction connection.
    session_factory = async_sessionmaker(
        bind=db_connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )

    async def override_get_db_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    application.dependency_overrides[get_db_session] = override_get_db_session

    # Populate app.state manually (lifespan is not triggered by ASGITransport).
    dict_http = httpx.AsyncClient(limits=httpx.Limits(max_connections=12))
    application.state.text_fetcher = FakeTextFetcher()
    application.state.dictionary_client = DictionaryApiClient(dict_http)
    application.state.redis_cache = RedisCache(redis_url)

    yield application

    application.dependency_overrides.clear()
    await dict_http.aclose()
    await application.state.redis_cache.close()


@pytest_asyncio.fixture
async def async_client(integration_app) -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client for integration tests."""
    async with AsyncClient(
        transport=ASGITransport(app=integration_app),
        base_url="http://test",
    ) as client:
        yield client
