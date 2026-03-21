# atlas-text-service

A high-performance async Python backend that fetches, stores, searches, and defines words from text paragraphs. Built with FastAPI, PostgreSQL full-text search, and Redis caching.

---

## Table of Contents

- [Quick Start](#quick-start)
- [Prerequisites](#prerequisites)
- [Running with Docker](#running-with-docker)
- [Running Locally](#running-locally)
- [API Reference](#api-reference)
- [Configuration](#configuration)
- [Project Structure](#project-structure)
- [Architecture](#architecture)
- [Running Tests](#running-tests)
- [Technical Decisions](#technical-decisions)
- [AI Assistance Declaration](#ai-assistance-declaration)

---

## Quick Start

```bash
# Clone the repository
git clone https://github.com/harsh-pateria/atlas-text-service.git
cd atlas-text-service

# Start all services (app + PostgreSQL + Redis)
docker compose up --build

# Verify health
curl http://localhost:8000/health
```

---

## Prerequisites

| Tool | Version | Required for |
|---|---|---|
| Docker | 20+ | Running the full stack |
| Docker Compose v2 | 2.0+ | Orchestrating services |
| Python | 3.10+ | Local development / tests |

---

## Running with Docker

```bash
# Build and start all services in the foreground
docker compose up --build

# Or detached
docker compose up --build -d

# Follow logs
docker compose logs -f app

# Stop everything
docker compose down
```

The app container automatically runs `alembic upgrade head` before starting uvicorn, so the database schema is created on first boot.

### Verifying the stack

```bash
# Health check — expects {"status": "healthy", "database": "ok", "cache": "ok"}
curl http://localhost:8000/health

# Fetch and store a paragraph
curl -X POST http://localhost:8000/fetch

# Search stored paragraphs
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"words": ["light", "shadow"], "operator": "OR"}'

# Get definitions for top-10 most frequent words
curl http://localhost:8000/dictionary
```

---

## Running Locally

```bash
# 1. Install pip (Ubuntu/Debian — skip if already installed)
curl -sS https://bootstrap.pypa.io/get-pip.py | python3 - --user

# 2. Create and activate a virtualenv
python3 -m pip install --user virtualenv
python3 -m virtualenv .venv
source .venv/bin/activate

# 3. Install project and dev dependencies
pip install -e ".[dev]"

# 4. Configure environment variables
cp .env.example .env
# Edit .env to point DATABASE_URL and REDIS_URL at running instances

# 5. Apply migrations
alembic upgrade head

# 6. Start the server
uvicorn main:app --reload
```

---

## API Reference

### `POST /fetch`

Fetches one paragraph (50 sentences) from [metaphorpsum.com](http://metaphorpsum.com), persists it to PostgreSQL, and returns it. Each call stores a new independent paragraph.

**Response `201 Created`:**

```json
{
  "paragraph": {
    "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "content": "The light filters through the ancient oak ...",
    "word_count": 247,
    "fetched_at": "2024-01-15T10:30:00Z",
    "created_at": "2024-01-15T10:30:00Z"
  },
  "message": "Paragraph fetched and stored successfully."
}
```

**Error `503 Service Unavailable`:** Returned if metaphorpsum.com is unreachable after 3 retries.

---

### `POST /search`

Searches stored paragraphs using PostgreSQL full-text search.

**Request body:**

```json
{
  "words": ["light", "shadow", "fire"],
  "operator": "OR",
  "page": 1,
  "page_size": 20
}
```

| Field | Type | Default | Description |
|---|---|---|---|
| `words` | `string[]` | — | One or more search terms (required, min 1) |
| `operator` | `"AND"` \| `"OR"` | `"AND"` | AND: all words must appear; OR: any word suffices |
| `page` | `integer` | `1` | Page number (1-indexed) |
| `page_size` | `integer` | `20` | Results per page (1–100) |

**Response `200 OK`:**

```json
{
  "results": [
    {
      "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
      "content": "The light filters through ...",
      "word_count": 247,
      "fetched_at": "2024-01-15T10:30:00Z",
      "created_at": "2024-01-15T10:30:00Z"
    }
  ],
  "total": 42,
  "page": 1,
  "page_size": 20,
  "total_pages": 3
}
```

**Error `422 Unprocessable Entity`:** Returned for empty word list or invalid operator.

---

### `GET /dictionary`

Returns definitions for the top-10 most frequently occurring (non-stop) words across all stored paragraphs. Definitions are fetched from [dictionaryapi.dev](https://dictionaryapi.dev) and cached in Redis for 24 hours.

**Response `200 OK`:**

```json
{
  "entries": [
    {
      "word": "ephemeral",
      "frequency": 42,
      "phonetic": "/ɪˈfɛm(ə)r(ə)l/",
      "definitions": [
        {
          "part_of_speech": "adjective",
          "definition": "Lasting for a very short time.",
          "example": "fashions are ephemeral"
        }
      ]
    }
  ],
  "total_words_analyzed": 10
}
```

Common English stop words ("the", "a", "of", "is", …) are excluded from the frequency count before selecting the top 10.

---

### `GET /health`

Returns the health status of the service and its dependencies.

**Response `200 OK`:**

```json
{
  "status": "healthy",
  "version": "1.0.0",
  "database": "ok",
  "cache": "ok"
}
```

| `status` | Meaning |
|---|---|
| `healthy` | DB and Redis are both reachable |
| `degraded` | DB is up but Redis is unavailable (service still functions) |
| `unhealthy` | DB is unreachable (returns `503`) |

---

## Configuration

All configuration is managed via environment variables (or a `.env` file). Copy `.env.example` to `.env` and adjust as needed.

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | — | PostgreSQL DSN (`postgresql+asyncpg://...`). **Required.** |
| `DATABASE_POOL_SIZE` | `5` | SQLAlchemy connection pool size |
| `DATABASE_POOL_MAX_OVERFLOW` | `10` | Max connections above pool size |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL |
| `REDIS_TTL_SECONDS` | `86400` | Cache TTL in seconds (24h) |
| `METAPHORPSUM_URL` | `http://metaphorpsum.com/paragraphs/1/50` | Text source URL |
| `METAPHORPSUM_TIMEOUT_SECONDS` | `30.0` | HTTP timeout for text fetcher |
| `DICTIONARY_API_BASE_URL` | `https://api.dictionaryapi.dev/api/v2/entries/en` | Dictionary API base URL |
| `DICTIONARY_API_TIMEOUT_SECONDS` | `10.0` | HTTP timeout for dictionary lookups |
| `HTTP_RETRY_MAX_ATTEMPTS` | `3` | Max retry attempts for external APIs |
| `HTTP_RETRY_WAIT_MIN_SECONDS` | `1.0` | Min wait between retries (exponential backoff) |
| `HTTP_RETRY_WAIT_MAX_SECONDS` | `10.0` | Max wait between retries |
| `TOP_WORDS_COUNT` | `10` | Number of top words returned by `/dictionary` |
| `SEARCH_DEFAULT_PAGE_SIZE` | `20` | Default page size for `/search` |
| `SEARCH_MAX_PAGE_SIZE` | `100` | Maximum page size for `/search` |
| `DEBUG` | `false` | Enable debug logging and OpenAPI docs at `/docs` |

---

## Project Structure

```
atlas-text-service/
├── src/
│   ├── core/
│   │   ├── config.py              # pydantic-settings BaseSettings
│   │   └── stop_words.py          # frozenset of ~179 English stop words
│   ├── domain/
│   │   ├── entities.py            # Paragraph, DictionaryEntry, SearchOperator, exceptions
│   │   └── interfaces.py          # Abstract ports: ParagraphRepository, TextFetcher, Dictionary, Cache
│   ├── application/
│   │   └── use_cases.py           # FetchParagraph, SearchParagraphs, GetDictionary use cases
│   ├── infrastructure/
│   │   ├── database/
│   │   │   ├── session.py         # Async engine + session factory
│   │   │   ├── models.py          # SQLAlchemy ORM (ParagraphModel)
│   │   │   ├── repository.py      # PostgresParagraphRepository
│   │   │   └── migrations/        # Alembic — hand-written initial migration
│   │   ├── cache/
│   │   │   └── redis_client.py    # RedisCache with graceful degradation
│   │   └── external/
│   │       ├── metaphorpsum_client.py   # TextFetcher with tenacity retries
│   │       └── dictionary_client.py     # DictionaryApi client
│   └── api/
│       ├── schemas.py             # Pydantic request/response models
│       ├── dependencies.py        # FastAPI Depends() DI graph
│       ├── routes.py              # Endpoint handlers
│       └── middleware.py          # RequestID middleware + JSON logging
├── tests/
│   ├── conftest.py                # Shared fixtures (testcontainers, fake adapters)
│   ├── unit/                      # Use case + schema tests (no DB/network)
│   └── integration/               # Full endpoint tests against real containers
├── main.py                        # FastAPI app factory + lifespan
├── docker-compose.yml             # app + postgres:16 + redis:7-alpine
├── docker-compose.test.yml        # Test runner stage (unit tests only in Docker)
├── Dockerfile                     # Multi-stage: builder → runtime + test-runner
├── entrypoint.sh                  # alembic upgrade head → uvicorn
├── alembic.ini
├── pyproject.toml                 # Dependencies + tool config (pytest, ruff, mypy)
└── .env.example
```

---

## Architecture

The service follows **Clean Architecture** with strict inward-only dependencies:

```
Domain (entities, interfaces — zero external dependencies)
    ↑
Application (use cases — depends only on Domain)
    ↑
Infrastructure (DB, Redis, HTTP clients — implements Domain interfaces)
    ↑
API (routes, schemas, DI — orchestrates everything)
```

**Domain** defines what the system does (`Paragraph`, `SearchOperator`, `ParagraphRepositoryPort`). **Infrastructure** defines how it does it (`PostgresParagraphRepository`, `RedisCache`). The application layer never imports from infrastructure — it only depends on abstract interfaces (ports). This makes use cases testable with simple in-memory fakes without starting any containers.

### Database schema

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
CREATE INDEX idx_paragraphs_created_at   ON paragraphs (created_at DESC);
```

`search_vector` is a PostgreSQL generated column — it is always in sync with `content` and never touched by the application.

---

## Running Tests

Tests require Docker to be running (testcontainers spins up real PostgreSQL and Redis containers for integration tests).

```bash
# Activate the virtualenv
source .venv/bin/activate

# Unit tests only — fast, no Docker needed
DATABASE_URL=postgresql+asyncpg://x:x@localhost/x REDIS_URL=redis://localhost/0 \
  pytest tests/unit/ -v

# Full suite — 33 unit + 15 integration (requires Docker)
DATABASE_URL=postgresql+asyncpg://x:x@localhost/x REDIS_URL=redis://localhost/0 \
  pytest tests/ -v

# With coverage report
DATABASE_URL=postgresql+asyncpg://x:x@localhost/x REDIS_URL=redis://localhost/0 \
  pytest tests/ --cov=src --cov-report=term-missing
```

> **Note:** `DATABASE_URL` and `REDIS_URL` must be set as environment variables to satisfy pydantic-settings validation on import. Integration tests override them internally with the testcontainers URLs — the values above are never used to make real connections during the test run.

### Test strategy

| Layer | Approach | What it catches |
|---|---|---|
| Unit | In-memory fakes (no I/O) | Use case logic, schema validation, entity behaviour |
| Integration | Real PostgreSQL + Redis via testcontainers | FTS SQL correctness, GIN index usage, cache population, pagination |

Integration tests use `join_transaction_mode="create_savepoint"` — each test runs inside a transaction that is rolled back on teardown, giving clean state per test without recreating the schema.

---

## Technical Decisions

### FastAPI vs Flask vs Django REST Framework
FastAPI is async-native via `asyncio`. This is critical for `/dictionary`, which fires 10 parallel HTTP requests to `dictionaryapi.dev` using `asyncio.gather`. With a synchronous framework those requests would be sequential — ~10× slower. FastAPI also provides Pydantic v2 validation and OpenAPI generation out of the box.

### PostgreSQL vs NoSQL
PostgreSQL's native FTS (`tsvector` + GIN index) provides production-grade search without a separate Elasticsearch service. Data is structured (fixed paragraph schema), making a relational database the natural fit. Elasticsearch would only be justified at much larger scale or for faceted/multilingual search.

### `tsvector` as a Stored Generated Column + GIN Index
`GENERATED ALWAYS AS (to_tsvector('english', content)) STORED` keeps the search vector automatically in sync with `content` — no application code maintains it. The GIN index makes `@@` queries O(log n) regardless of table size. Computing `tsvector` at query time would skip the index entirely.

### AND/OR via `tsquery` Operators
`to_tsquery('english', 'word1 & word2')` for AND, `'word1 | word2'` for OR. Query planning is delegated to PostgreSQL's FTS engine, which uses the GIN index optimally. Loading all paragraphs into Python and filtering in memory is O(n) and unindexable.

### SQLAlchemy 2.0 Async + asyncpg
SQLAlchemy 2.0's async API provides entity mapping and connection pooling using `asyncpg` (fastest pure-Python PostgreSQL driver) under the hood. Raw `asyncpg` would require manual SQL construction, breaking Clean Architecture's entity abstractions. Synchronous ORM would block the event loop.

### Alembic for Migrations
`CREATE TABLE IF NOT EXISTS` in application startup creates race conditions in multi-replica deployments and cannot express schema evolution. Alembic provides version-controlled, reversible migrations. The initial migration is hand-written (not autogenerated) because SQLAlchemy cannot express `GENERATED ALWAYS AS` DDL.

### Redis Caching — 24h TTL + Graceful Degradation
Dictionary definitions change rarely. `is_available()` wraps Redis `PING` in `try/except` so a Redis outage causes the endpoint to proceed without caching (slower but still functional). Hard failure on Redis unavailability would be an unnecessary availability dependency.

### Stop Words Filtering
Without filtering, the top-10 words across English text are always function words ("the", "a", "of"). Filtering ~179 common stop words before the frequency count ensures `/dictionary` returns meaningful results. Implemented as a `frozenset` in `src/core/stop_words.py`, passed as SQL bind parameters.

### Word Frequency in SQL vs Python `Counter`
A Python `Counter` requires loading full paragraph content into memory. The SQL approach uses `regexp_split_to_table` + `GROUP BY` + `COUNT` — aggregating on the server with set-based operations, significantly more memory-efficient as paragraph count grows.

### tenacity for Retries
`metaphorpsum.com` and `dictionaryapi.dev` are public services with no SLA. `tenacity` provides declarative exponential backoff. **404 from the dictionary API is not retried** — it is a deterministic "word not found" result, not a transient failure.

### httpx vs aiohttp vs requests
`httpx` provides identical sync and async interfaces, simplifying test setup. Its `AsyncClient` supports connection pooling as a long-lived instance stored in the app lifespan. `requests` is synchronous only and would block the event loop. `aiohttp` is async-only with a more verbose API.

### testcontainers-python for Integration Tests
Mocking the repository means tests only verify use case logic — they would never catch a bug in the FTS SQL, the generated column, or the GIN index. Real containers make tests genuinely end-to-end at the cost of ~10s container startup and a Docker dependency in CI.

### JSON Logging + Request ID Middleware
`python-json-logger` formats every log record as JSON. A `ContextVar` stores the request ID for the lifetime of each async request so any logger at any layer can include it without explicit parameter passing. JSON logs are indexable by aggregation services (Datadog, Loki, CloudWatch).

### Non-root Docker User
Running as root inside a container means a compromised process has root privileges, potentially enabling host escape. `useradd --uid 1001 appuser` in the Dockerfile runtime stage ensures minimal privileges — standard practice flagged by container security scanners (Trivy, Snyk).

### `pyproject.toml` vs `requirements.txt`
`pyproject.toml` (PEP 517/518/621) consolidates project metadata, production dependencies, dev/test dependencies, and tool configuration (pytest, ruff, mypy) in one file. `requirements.txt` cannot separate dev from prod dependencies cleanly and lacks tool configuration support.

---

## AI Assistance Declaration

As per Portcast's assignment instructions:

**AI-assisted sections:**
- Boilerplate for Pydantic schema definitions (`src/api/schemas.py`)
- Alembic `env.py` async migration pattern
- `python-json-logger` configuration in `main.py`
- Initial structure of integration test fixtures in `tests/conftest.py`

**Written from own thought process:**
- Architecture decisions and layer separation (domain → application → infrastructure → api)
- Database schema: choosing `GENERATED ALWAYS AS` for `tsvector` over trigger-based updates, and the rationale for a GIN index
- Stop words filtering decision and implementation (`src/core/stop_words.py`)
- SQL word frequency aggregation using `regexp_split_to_table` (Python `Counter` explicitly rejected)
- Cache key versioning strategy (`dict:v1:{word}`) for namespace invalidation
- Graceful Redis degradation pattern in `GetDictionaryUseCase`
- Retry strategy: distinguishing retryable errors (network, 5xx) from non-retryable ones (404) in `dictionary_client.py`
- `asyncio.gather` for parallel dictionary API calls
- testcontainers choice over mocked DB for integration tests
- All technical decision rationale in this README
