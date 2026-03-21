# Atlas Text Service — Implementation Plan

## System State (as of 2026-03-20)

| Tool | Status | Version |
|---|---|---|
| Python 3 | ✅ Installed | 3.10.12 |
| pip | ❌ Missing | — |
| poetry | ❌ Not installed | — |
| Docker | ✅ Running | 29.3.0 |
| Docker Compose v2 | ✅ Installed | v2.35.1 |
| ruff | ❌ Not installed | — |
| mypy | ❌ Not installed | — |
| pytest | ❌ Not installed | — |
| All Python packages | ❌ None installed | — |

**Key note:** Python 3.10.12 is installed (not 3.12 as originally planned). All chosen libraries support Python ≥3.10, so this is fine. The `Dockerfile` will still use `python:3.12-slim` for the container image. Local dev runs on 3.10.

---

## System Setup Plan

Two modes: **Docker-first** (primary — no local Python packages needed) and **Local dev** (for running tests outside Docker).

### Step 1 — Fix pip and venv (required for local dev)

```bash
sudo apt update
sudo apt install python3-pip python3-venv -y
```

Verify: `python3 -m pip --version`

### Step 2 — Install pipx (isolated global tool runner)

```bash
python3 -m pip install --user pipx
python3 -m pipx ensurepath
# Reload shell:
source ~/.bashrc
```

### Step 3 — Install Poetry via pipx

```bash
pipx install poetry
poetry --version  # should print e.g. Poetry 1.8.x
```

**Why Poetry over plain pip+venv?**
Poetry manages both the virtualenv and the lock file (`poetry.lock`) automatically. `pip install -r requirements.txt` with unpinned requirements leads to non-reproducible environments. Poetry's lock file ensures every developer and CI run installs identical package versions.

### Step 4 — Create project and install dependencies

```bash
cd /home/harsh/Desktop/code/atlas-text-service

# Initialize virtualenv and install all deps from pyproject.toml
poetry install --with dev

# Activate the virtualenv
poetry shell
```

Verify: `python --version` (should show 3.10.x), `pytest --version`, `ruff --version`

### Step 5 — Configure environment variables

```bash
cp .env.example .env
# Edit .env — at minimum set:
# DATABASE_URL=postgresql+asyncpg://atlas:atlas@localhost:5432/atlas_text_service
# REDIS_URL=redis://localhost:6379/0
```

### Step 6 — Run the full stack (Docker-first path)

```bash
# Build and start all services (app + postgres + redis)
docker compose up --build

# Verify:
curl http://localhost:8000/health
# Expected: {"status": "healthy", "database": "ok", "cache": "ok"}
```

The app container runs `alembic upgrade head` automatically before starting uvicorn (via the entrypoint script), so the DB schema is created on first boot.

### Step 7 — Run tests

**Option A: Local (requires poetry shell + Docker for testcontainers)**
```bash
# testcontainers spins up its own postgres + redis containers automatically
poetry run pytest --cov=src --cov-report=term-missing -v
```

**Option B: Inside Docker**
```bash
docker compose run --rm app pytest --cov=src --cov-report=term-missing -v
```

### Step 8 — Linting and type checking (optional, pre-commit)

```bash
poetry run ruff check src/ tests/
poetry run ruff format src/ tests/
poetry run mypy src/
```

---

## What testcontainers requires

`testcontainers-python` spins up real Docker containers during the test run. This requires:
1. Docker daemon running (✅ already confirmed)
2. The user running tests must have Docker access (no `sudo` needed if user is in `docker` group)

Check: `docker ps` — if this works without sudo, testcontainers will work.

---

## Context

This is the Portcast Sr. Software Engineer take-home assignment. The goal is to build `atlas-text-service`, a Python backend with 3 endpoints (`/fetch`, `/search`, `/dictionary`) demonstrating Senior+ engineering: Clean Architecture, async performance, observability, and DevOps discipline. The plan below fills all gaps found in the original `implementation_plan.md` and documents every technical decision explicitly so the README can be authored directly from this document.

---

## Architecture

Clean Architecture with strict inward-only dependencies:

```
Domain (entities, interfaces — no external deps)
    ↑
Application (use cases — depends only on Domain)
    ↑
Infrastructure (DB, Redis, HTTP clients — implements Domain interfaces)
    ↑
API (routes, schemas, DI — orchestrates everything)
```

---

## Full Directory Structure

```
atlas-text-service/
├── src/
│   ├── core/
│   │   ├── config.py              # pydantic-settings BaseSettings
│   │   └── stop_words.py          # frozenset of English stop words
│   ├── domain/
│   │   ├── entities.py            # Paragraph, DictionaryEntry, WordFrequency, SearchOperator
│   │   └── interfaces.py          # ABCs: ParagraphRepositoryPort, TextFetcherPort, DictionaryPort, CachePort
│   ├── application/
│   │   └── use_cases.py           # FetchParagraphUseCase, SearchParagraphsUseCase, GetDictionaryUseCase
│   ├── infrastructure/
│   │   ├── database/
│   │   │   ├── session.py         # Async engine + AsyncSessionLocal
│   │   │   ├── models.py          # SQLAlchemy ORM models (ParagraphModel)
│   │   │   ├── repository.py      # PostgresParagraphRepository (implements ParagraphRepositoryPort)
│   │   │   └── migrations/
│   │   │       ├── env.py
│   │   │       ├── script.py.mako
│   │   │       └── versions/0001_initial.py
│   │   ├── cache/
│   │   │   └── redis_client.py    # RedisCache (implements CachePort)
│   │   └── external/
│   │       ├── metaphorpsum_client.py  # MetaphorsumClient (implements TextFetcherPort)
│   │       └── dictionary_client.py   # DictionaryApiClient (implements DictionaryPort)
│   └── api/
│       ├── schemas.py             # Pydantic request/response models
│       ├── dependencies.py        # FastAPI Depends() DI graph
│       ├── routes.py              # Endpoint handlers
│       └── middleware.py          # RequestIDMiddleware + JSON logging
├── tests/
│   ├── conftest.py                # testcontainers fixtures, async client, DB/Redis setup
│   ├── unit/
│   │   ├── test_use_cases.py
│   │   ├── test_entities.py
│   │   └── test_schemas.py
│   └── integration/
│       ├── test_fetch_endpoint.py
│       ├── test_search_endpoint.py
│       └── test_dictionary_endpoint.py
├── main.py                        # FastAPI app factory + lifespan
├── docker-compose.yml             # app + postgres + redis with healthchecks
├── Dockerfile                     # Multi-stage, non-root user
├── .env.example                   # Template for required env vars
├── .dockerignore
├── pyproject.toml                 # All deps + tool config (ruff, mypy, pytest)
├── alembic.ini
└── README.md
```

---

## Technical Decisions (for README)

### 1. FastAPI vs Flask vs Django REST Framework
**Decision:** FastAPI
**Why:** Async-native (`asyncio`), critical for concurrent outbound HTTP calls in `/dictionary` (10 parallel fetches). Pydantic v2 built in for validation + OpenAPI auto-docs. Flask requires flask-async + marshmallow extensions; DRF is sync-first and Django ORM lacks first-class async support.

### 2. PostgreSQL vs NoSQL
**Decision:** PostgreSQL
**Why:** Native Full-Text Search (`tsvector` + `GIN` index) eliminates need for a separate Elasticsearch service. Data is structured. If requirements grew to faceted search, multilingual FTS, or sub-100ms latency at massive scale, Elasticsearch would be justified.

### 3. tsvector as Stored Generated Column + GIN Index
**Decision:** `GENERATED ALWAYS AS (to_tsvector('english', content)) STORED` + `GIN` index
**Why:** Generated column ensures tsvector is always in sync — no application-side maintenance. GIN index makes `@@` queries O(log n) instead of O(n). Alternative (compute at query time) cannot use the index.

### 4. AND/OR via tsquery operators
**Decision:** `to_tsquery('english', 'word1 & word2')` for AND, `'word1 | word2'` for OR
**Why:** Leverages PostgreSQL's FTS query planner. Alternative (Python-side filtering after full table scan) defeats the purpose of FTS and doesn't scale.

### 5. SQLAlchemy 2.0 Async + asyncpg
**Decision:** SQLAlchemy 2.0 with asyncpg dialect
**Why:** Raw asyncpg is faster but requires manual SQL and result mapping, breaking Clean Architecture abstractions. SQLAlchemy provides entity mapping, connection pooling, and async support via `create_async_engine`. Sync ORM would block the event loop.

### 6. Alembic for Migrations
**Decision:** Alembic
**Why:** `CREATE TABLE IF NOT EXISTS` in startup code cannot express schema changes over time and creates race conditions in multi-replica deployments. Alembic provides version-controlled, reversible schema history integrated with SQLAlchemy.

### 7. Redis Caching with 24h TTL + Graceful Degradation
**Decision:** 24h TTL, `is_available()` check before every cache operation
**Why:** Dictionary definitions are essentially immutable — 24h TTL balances freshness vs API call reduction. Graceful degradation means Redis outage downgrades performance but does not fail the `/dictionary` endpoint. Hard failure would create an unnecessary availability dependency.

### 8. Stop Words Filtering (critical decision)
**Decision:** Filter ~179 common English stop words before computing top-10 word frequency
**Why:** Without this, the top-10 will always be function words ("the", "a", "of", "and") — meaningful but uninteresting dictionary lookups. The stop words list is a `frozenset` in `src/core/stop_words.py`, passed to SQL as bind parameters.

### 9. Word Frequency in SQL vs Python Counter
**Decision:** SQL aggregation with `regexp_split_to_table` + `GROUP BY` + `COUNT`
**Why:** Python Counter approach requires loading all paragraph content into memory. The SQL approach processes on the server with set-based operations, significantly more memory-efficient for large datasets. Trade-off: more complex SQL.

### 10. tenacity for External API Retries
**Decision:** `tenacity` with exponential backoff (3 retries, 1–10s wait)
**Why:** `metaphorpsum.com` and `dictionaryapi.dev` are public services with no SLA. Manual retry loops are verbose and error-prone. Critically: 404 responses from the dictionary API are NOT retried (deterministic "word not found" result).

### 11. httpx vs aiohttp vs requests
**Decision:** `httpx.AsyncClient`
**Why:** Sync and async on the same API — simpler test setup. Native connection pooling when held as long-lived instance in lifespan. `requests` is sync-only (blocks event loop). `aiohttp` is async-only with a slightly more verbose API.

### 12. testcontainers-python for Integration Tests
**Decision:** Real PostgreSQL + Redis containers via `testcontainers`
**Why:** Mocking the repository means integration tests don't exercise the actual FTS SQL, generated column, or GIN index. Real containers catch SQL-level bugs. Trade-off: 5-15s container startup overhead and Docker required in CI.

### 13. JSON Logging + Request ID Middleware
**Decision:** `python-json-logger` with a `contextvars.ContextVar` request ID
**Why:** JSON logs are machine-parseable for aggregation services. Request IDs correlate log lines across layers for a single request. Plain-text logs cannot be indexed on structured fields.

### 14. Non-root Docker User
**Decision:** `useradd --uid 1001 appuser` in Dockerfile
**Why:** Running as root in a container means a compromised process has root privileges inside the container, which can be sufficient for host escape in some configurations. Standard security requirement flagged by Trivy/Snyk scanners.

### 15. pyproject.toml vs requirements.txt
**Decision:** `pyproject.toml` (PEP 517/518/621)
**Why:** Modern standard consolidating project metadata, dependency declarations (with version bounds), dev/test dependency separation, and tool configuration (pytest, mypy, ruff) in one file. `requirements.txt` alone is a dated approach for a Senior+ submission.

---

## Entity Schemas

**`Paragraph`:** `id: UUID`, `content: str`, `word_count: int`, `fetched_at: datetime`, `created_at: datetime`

**`WordFrequency`:** `word: str`, `count: int`

**`DictionaryEntry`:** `word: str`, `phonetic: str | None`, `definitions: list[WordDefinition]`

**`WordDefinition`:** `part_of_speech: str`, `definition: str`, `example: str | None`

**`SearchOperator` enum:** `AND = "AND"`, `OR = "OR"`

---

## Pydantic API Schemas (`src/api/schemas.py`)

**Requests:**
- `SearchRequest`: `words: list[str]` (min 1), `operator: Literal["AND","OR"] = "AND"`, `page: int = 1`, `page_size: int = Field(20, ge=1, le=100)`

**Responses:**
- `ParagraphResponse`: mirrors Paragraph entity fields
- `FetchResponse`: `paragraph: ParagraphResponse`, `message: str`
- `SearchResponse`: `results: list[ParagraphResponse]`, `total: int`, `page: int`, `page_size: int`, `total_pages: int`
- `DictionaryEntryResponse`: `word`, `phonetic`, `frequency: int`, `definitions: list[WordDefinitionResponse]`
- `DictionaryResponse`: `entries: list[DictionaryEntryResponse]`, `total_words_analyzed: int`
- `HealthResponse`: `status: Literal["healthy","degraded","unhealthy"]`, `database: Literal["ok","error"]`, `cache: Literal["ok","unavailable"]`
- `ErrorResponse`: `error: str`, `detail: str | None`, `request_id: str | None`

---

## Database Schema

```sql
CREATE TABLE paragraphs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    content       TEXT NOT NULL,
    word_count    INTEGER NOT NULL,
    fetched_at    TIMESTAMPTZ NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    search_vector TSVECTOR GENERATED ALWAYS AS (
                      to_tsvector('english', content)
                  ) STORED
);

CREATE INDEX idx_paragraphs_search_vector ON paragraphs USING GIN (search_vector);
CREATE INDEX idx_paragraphs_created_at ON paragraphs (created_at DESC);
```

**Word frequency query (runs in SQL):**
```sql
SELECT word, COUNT(*) AS frequency
FROM paragraphs,
     regexp_split_to_table(lower(content), '[^a-z]+') AS word
WHERE length(word) > 2
  AND word NOT IN :stop_words
GROUP BY word
ORDER BY frequency DESC
LIMIT :limit;
```

**FTS queries:**
- AND: `WHERE search_vector @@ to_tsquery('english', 'word1 & word2')`
- OR: `WHERE search_vector @@ to_tsquery('english', 'word1 | word2')`

---

## Use Case Logic

### `FetchParagraphUseCase.execute()`
1. Call `text_fetcher.fetch_paragraph()` → raw text (tenacity retries on network errors)
2. Compute `word_count` by splitting on whitespace
3. Build `Paragraph` entity with new UUID + UTC timestamps
4. Call `paragraph_repo.save(paragraph)`
5. Return saved `Paragraph`
6. Propagate `ExternalServiceUnavailableError` on final retry failure → HTTP 503

### `SearchParagraphsUseCase.execute(words, operator, page, page_size)`
1. Validate `words` is non-empty → `ValidationError` if empty
2. Lowercase + strip each word
3. Delegate to `paragraph_repo.search(words, operator, page, page_size)`
4. Return `(list[Paragraph], total_count)`

### `GetDictionaryUseCase.execute()`
1. `paragraph_repo.get_top_word_frequencies(limit=10)` — SQL aggregation with stop words filter
2. For each word:
   a. Check `cache.is_available()` — if False, skip cache entirely (graceful degradation)
   b. Try `cache.get(f"dict:v1:{word}")` — if hit, deserialize JSON → `DictionaryEntry`
   c. On miss: `dictionary_client.get_definition(word)` (parallel via `asyncio.gather`)
   d. If found and cache available: `cache.set(key, json, ttl=86400)`
   e. If 404 from dictionary API: cache `None` sentinel for 1h to avoid repeated 404s
3. Return list of `(WordFrequency, DictionaryEntry | None)` pairs

**Note:** Dictionary API calls for cache misses use `asyncio.gather` across all 10 words simultaneously.

---

## Infrastructure Details

### Redis (`redis_client.py`)
- Cache key convention: `dict:v1:{word}` (versioned prefix allows invalidation without flush)
- Serialization: JSON (never pickle — security risk)
- TTL: `settings.REDIS_TTL_SECONDS` (default 86400s)
- `is_available()`: wraps `PING` in `try/except (ConnectionError, TimeoutError, RedisError)` → bool

### External Clients
- `metaphorpsum_client.py`: URL `http://metaphorpsum.com/paragraphs/1/50`, plain text response, tenacity retry on connect/timeout/5xx errors
- `dictionary_client.py`: URL `https://api.dictionaryapi.dev/api/v2/entries/en/{word}`, JSON response. 404 → return `None` (no retry). Parse: `meanings[].definitions[].definition + partOfSpeech + example`

### FastAPI DI Graph (`dependencies.py`)
```
get_db_session()
    └── get_paragraph_repository(session)
            ├── get_fetch_use_case(text_fetcher, repo)
            ├── get_search_use_case(repo)
            └── get_dictionary_use_case(repo, dict_client, cache)

get_redis_cache()        → reads from app.state
get_text_fetcher()       → reads from app.state
get_dictionary_client()  → reads from app.state
```
Singletons (httpx clients, Redis) stored on `app.state` via `lifespan` context manager in `main.py`.

---

## Endpoint Specifications

| Endpoint | Method | Request | Response | Status |
|---|---|---|---|---|
| `/fetch` | POST | None | `FetchResponse` | 201 / 503 |
| `/search` | POST | `SearchRequest` (JSON body) | `SearchResponse` | 200 / 422 |
| `/dictionary` | GET | None | `DictionaryResponse` | 200 |
| `/health` | GET | None | `HealthResponse` | 200 / 503 |

**`/fetch` is POST** (not GET) because it causes a side effect (stores data). Idempotency note: each call stores a new paragraph — duplicates are allowed per assignment spec.

---

## Observability

- **`src/api/middleware.py`** — `RequestIDMiddleware` (Starlette `BaseHTTPMiddleware`):
  - Reads/generates `X-Request-ID` per request
  - Stores in `contextvars.ContextVar` for cross-layer access
  - Adds `X-Request-ID` to response headers
  - Logs request start/end with method, path, status code, duration (ms) as JSON

- **JSON logging**: `python-json-logger` configured in `main.py`. Every log record includes: `timestamp`, `level`, `message`, `request_id`, `service`, `version`

---

## Docker Configuration

### `Dockerfile` (Multi-stage)
- **Stage 1 (`builder`):** `python:3.12-slim`, installs all dependencies
- **Stage 2 (`runtime`):** fresh `python:3.12-slim`, copies installed packages from builder, creates non-root user (`appuser`, UID 1001)
- Entrypoint script: runs `alembic upgrade head` then starts uvicorn
- Never runs as root

### `docker-compose.yml`
- `postgres:16` with named volume, healthcheck (`pg_isready`), interval 10s, retries 5
- `redis:7-alpine` with named volume, healthcheck (`redis-cli ping`)
- `app` with `depends_on: {postgres: {condition: service_healthy}, redis: {condition: service_healthy}}`
- App healthcheck: `curl -f http://localhost:8000/health`

---

## Testing Strategy

### Unit Tests (`tests/unit/`)
All use mocked ports (`unittest.mock.AsyncMock`).

- `test_use_cases.py`:
  - `FetchParagraphUseCase`: verifies `word_count` computed correctly, `save` called once, `ExternalServiceUnavailableError` propagated on fetcher failure
  - `SearchParagraphsUseCase`: raises on empty words, passes operator correctly to repo
  - `GetDictionaryUseCase`: cache hit → no dictionary API call; cache miss → API called + result cached; `is_available()=False` → bypasses cache but still returns definitions; 404 from API → `None` in result; all 10 words fetched in parallel

- `test_schemas.py`: `SearchRequest` rejects empty words, enforces `page_size` bounds, validates operator values

### Integration Tests (`tests/integration/`)
Use `testcontainers-python` with real PostgreSQL and Redis.

- `test_fetch_endpoint.py`: mocks `TextFetcherPort`, calls `POST /fetch`, verifies 201, verifies DB row exists, verifies `word_count` matches
- `test_search_endpoint.py`: seeds known paragraphs, tests AND (only both-word paragraphs returned), OR (any-word paragraphs returned), pagination (`total_pages` correct), empty result (200 + empty list)
- `test_dictionary_endpoint.py`: seeds paragraphs with known word frequencies, mocks `DictionaryPort`, verifies stop words excluded from top-10, verifies cache populated after first call (mock called once per word), verifies second call uses cache (mock not called again), verifies Redis-down path still returns data

### `tests/conftest.py` Fixtures
- `postgres_container` (session scope): `PostgreSqlContainer("postgres:16")`, runs Alembic migrations
- `redis_container` (session scope): `RedisContainer("redis:7")`
- `db_session` (function scope): wraps each test in a savepoint + rollback for clean state
- `test_app` (function scope): FastAPI with overridden dependencies pointing to test containers
- `async_client` (function scope): `httpx.AsyncClient` wrapping `test_app`

### pytest configuration (`pyproject.toml`)
```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

---

## Configuration (`src/core/config.py`)

Key settings with defaults:
```python
DATABASE_URL: PostgresDsn          # postgresql+asyncpg://...
DATABASE_POOL_SIZE: int = 5
DATABASE_POOL_MAX_OVERFLOW: int = 10
REDIS_URL: str = "redis://localhost:6379/0"
REDIS_TTL_SECONDS: int = 86400
METAPHORPSUM_URL: str = "http://metaphorpsum.com/paragraphs/1/50"
METAPHORPSUM_TIMEOUT_SECONDS: float = 30.0
DICTIONARY_API_BASE_URL: str = "https://api.dictionaryapi.dev/api/v2/entries/en"
DICTIONARY_API_TIMEOUT_SECONDS: float = 10.0
HTTP_RETRY_MAX_ATTEMPTS: int = 3
HTTP_RETRY_WAIT_MIN_SECONDS: float = 1.0
HTTP_RETRY_WAIT_MAX_SECONDS: float = 10.0
TOP_WORDS_COUNT: int = 10
SEARCH_DEFAULT_PAGE_SIZE: int = 20
SEARCH_MAX_PAGE_SIZE: int = 100
```

---

## Alembic Notes

- `alembic.ini`: `script_location = src/infrastructure/database/migrations`
- `env.py`: reads `settings.DATABASE_URL` dynamically; uses `asyncio.run()` + `run_sync` for async migration support
- `versions/0001_initial.py`: **must be hand-written** using `op.execute()` with raw SQL — SQLAlchemy autogenerate does NOT support `GENERATED ALWAYS AS` DDL

---

## pyproject.toml Dependencies

**Core:** `fastapi>=0.111`, `uvicorn[standard]>=0.29`, `sqlalchemy[asyncio]>=2.0`, `asyncpg>=0.29`, `alembic>=1.13`, `pydantic>=2.7`, `pydantic-settings>=2.2`, `httpx>=0.27`, `redis>=5.0`, `tenacity>=8.3`, `python-json-logger>=2.0`

**Dev/Test:** `pytest>=8.0`, `pytest-asyncio>=0.23`, `pytest-cov>=5.0`, `testcontainers[postgres,redis]>=4.0`, `ruff>=0.4`, `mypy>=1.9`

---

## Implementation Order

1. `pyproject.toml` + `.env.example` + `src/core/config.py`
2. `src/domain/entities.py` + `src/domain/interfaces.py`
3. `src/core/stop_words.py`
4. `src/infrastructure/database/session.py` + `models.py`
5. `alembic.ini` + `migrations/env.py` + `versions/0001_initial.py`
6. `src/infrastructure/database/repository.py`
7. `src/infrastructure/cache/redis_client.py`
8. `src/infrastructure/external/metaphorpsum_client.py` + `dictionary_client.py`
9. `src/application/use_cases.py`
10. `src/api/schemas.py` + `dependencies.py` + `routes.py` + `middleware.py`
11. `main.py`
12. `Dockerfile` + `docker-compose.yml` + `.dockerignore`
13. `tests/conftest.py` + unit tests + integration tests
14. `README.md`

---

## Verification Plan

1. `docker-compose up --build` — all 3 services start, app healthcheck passes
2. `POST /fetch` — 201, paragraph in response, row in DB
3. `POST /search` with `{"words": ["the"], "operator": "OR"}` — returns paragraphs
4. `POST /search` with AND on a very specific word pair — verify correct filtering
5. `GET /dictionary` — returns top-10 words (verify none are stop words), definitions present
6. `GET /dictionary` again immediately — response time drops (Redis cache hit)
7. `GET /health` — `{"status": "healthy", "database": "ok", "cache": "ok"}`
8. `pytest --cov=src --cov-report=term-missing` — target >90% coverage
9. Kill Redis container, call `GET /dictionary` — should still return 200 (degraded mode)
10. Check `X-Request-ID` header present in all responses

---

## Known Implementation Challenges

- **Generated column + Alembic:** autogenerate will not capture `GENERATED ALWAYS AS`. Migration must be hand-written with raw DDL via `op.execute()`.
- **Async Alembic migrations:** `env.py` requires `asyncio.run()` + `connectable.run_sync(do_migrations)` pattern — not the default Alembic template.
- **testcontainers ordering:** Both `postgres_container` and `redis_container` must be session-scoped and initialized before any test that needs them.
- **FTS word normalization:** `to_tsquery` will reject words with special characters. The search use case must sanitize input words before building the tsquery string.
- **`asyncio.gather` in dictionary use case:** All 10 dictionary API calls fire in parallel. Ensure the httpx `AsyncClient` connection pool is large enough (at least 10 connections) to avoid queuing.
