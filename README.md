# atlas-text-service

A high-performance Python backend built for the Portcast Sr. Software Engineer take-home assignment. Implements three endpoints for fetching, searching, and defining words from stored paragraphs.

---

## Quick Start

```bash
# 1. Clone and enter the directory
cd atlas-text-service

# 2. Start all services
docker compose up --build

# 3. Verify health
curl http://localhost:8000/health

# 4. Fetch a paragraph
curl -X POST http://localhost:8000/fetch

# 5. Search paragraphs
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"words": ["light", "shadow"], "operator": "OR"}'

# 6. Get word definitions
curl http://localhost:8000/dictionary
```

---

## Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/fetch` | Fetch 1 paragraph (50 sentences) from metaphorpsum.com, store it, return it |
| `POST` | `/search` | Search stored paragraphs using AND/OR full-text search |
| `GET` | `/dictionary` | Return definitions for the top-10 most frequent (non-stop) words |
| `GET` | `/health` | Service + dependency health status |

### `POST /search` — Request Body

```json
{
  "words": ["light", "shadow", "fire"],
  "operator": "OR",
  "page": 1,
  "page_size": 20
}
```

- `operator`: `"AND"` (all words must appear) or `"OR"` (any word suffices)
- `page_size`: 1–100, default 20

---

## Code Structure

```
atlas-text-service/
├── src/
│   ├── core/           # Configuration (pydantic-settings) + stop words list
│   ├── domain/         # Entities (Paragraph, DictionaryEntry, …) + abstract interfaces (ports)
│   ├── application/    # Use cases — pure business logic, depends only on domain
│   ├── infrastructure/ # Concrete implementations: PostgreSQL, Redis, HTTP clients
│   └── api/            # FastAPI routes, Pydantic schemas, DI, middleware
├── tests/
│   ├── unit/           # Use case + schema tests (no DB/network)
│   └── integration/    # Full endpoint tests against real containers (testcontainers)
├── main.py             # FastAPI app factory + lifespan
├── docker-compose.yml
└── Dockerfile
```

The architecture follows **Clean Architecture / Hexagonal** principles: dependencies always point inward. The domain layer has zero external dependencies. The application layer only imports from the domain. Infrastructure implements the abstract ports defined in the domain.

---

## Running Tests

```bash
# Install dependencies (requires pip + Python 3.10+)
pip install -e ".[dev]"

# Unit tests only (fast, no Docker needed)
pytest tests/unit/ -v

# All tests including integration (requires Docker running)
pytest --cov=src --cov-report=term-missing -v

# Integration tests only
pytest tests/integration/ -v -m integration
```

---

## System Setup (from scratch)

```bash
# 1. Fix pip (Ubuntu)
sudo apt update && sudo apt install python3-pip python3-venv -y

# 2. Install pipx + poetry
python3 -m pip install --user pipx && python3 -m pipx ensurepath
pipx install poetry

# 3. Install project dependencies
poetry install --with dev

# 4. Configure environment
cp .env.example .env
# Edit .env if running locally (non-Docker)

# 5. Run with Docker (recommended)
docker compose up --build
```

---

## Technical Decisions

### FastAPI vs Flask vs Django REST Framework
FastAPI is async-native via Python's `asyncio`. This is critical for the `/dictionary` endpoint, which fires 10 parallel HTTP requests (one per word) to `dictionaryapi.dev`. With Flask or synchronous Django, these requests would be sequential — ~10× slower. FastAPI also provides Pydantic v2 validation and OpenAPI schema generation out of the box, requiring no extra libraries.

### PostgreSQL vs NoSQL (MongoDB, Elasticsearch)
PostgreSQL's native Full-Text Search (`tsvector` + GIN index) provides production-grade search without a separate Elasticsearch service. The data is structured (fixed paragraph schema), making a relational DB the natural fit. If requirements grew to faceted search or multi-language FTS at massive scale, Elasticsearch would be justified.

### tsvector as Stored Generated Column + GIN Index
The `search_vector` column is `GENERATED ALWAYS AS (to_tsvector('english', content)) STORED`. PostgreSQL maintains this column automatically on every insert/update — no application code touches it. The GIN index makes `@@` FTS queries O(log n) regardless of table size. Computing `tsvector` at query time would skip the index and degrade to O(n).

### AND/OR via tsquery Operators
`to_tsquery('english', 'word1 & word2')` for AND; `'word1 | word2'` for OR. This delegates query planning to PostgreSQL's FTS engine, which can use the GIN index optimally. The alternative — loading all paragraphs into Python and filtering with `in` checks — is O(n) and unindexable.

### SQLAlchemy 2.0 Async + asyncpg
SQLAlchemy 2.0's async API provides entity mapping and connection pooling while using `asyncpg` under the hood (the fastest pure-Python PostgreSQL driver). Raw `asyncpg` would require manual SQL construction and result mapping, conflicting with Clean Architecture's entity-based abstractions. Synchronous ORM (SQLAlchemy 1.x) would block the event loop.

### Alembic for Migrations
`CREATE TABLE IF NOT EXISTS` in application startup creates race conditions in multi-replica deployments and cannot express schema evolution over time. Alembic provides version-controlled, reversible migrations integrated with SQLAlchemy's metadata. The initial migration is hand-written (not autogenerated) because SQLAlchemy cannot express `GENERATED ALWAYS AS` in its DDL API.

### Redis Caching — 24h TTL + Graceful Degradation
Dictionary definitions change rarely — 24 hours is a reasonable balance between freshness and reducing external API calls. `is_available()` wraps Redis `PING` in `try/except` so a Redis outage returns `False`, allowing the endpoint to proceed without caching (slower but functional). Hard failure on Redis unavailability would be an unnecessary availability dependency.

### Stop Words Filtering
Without filtering, the top-10 most frequent words across English text are always function words: "the", "a", "of", "is". Their dictionary definitions exist but are trivial. Filtering ~179 common English stop words before the frequency count ensures the `/dictionary` endpoint returns meaningful results. The stop words list is a `frozenset` in `src/core/stop_words.py`.

### Word Frequency in SQL vs Python Counter
A Python `Counter` approach requires loading the full content of every paragraph into memory, then splitting and counting in the Python interpreter. The SQL approach uses `regexp_split_to_table` + `GROUP BY` + `COUNT` — aggregating on the server with set-based operations. This is significantly more memory-efficient and faster as the paragraph count grows.

### tenacity for Retries
`metaphorpsum.com` and `dictionaryapi.dev` are public services with no SLA. `tenacity` provides declarative exponential backoff with configurable attempt counts, wait ranges, and exception matching. Manual `try/except` retry loops are verbose and error-prone. **404 from the dictionary API is not retried** — it is a deterministic "word not found" result.

### httpx vs aiohttp vs requests
`httpx` provides identical sync and async interfaces, making test setup straightforward. Its `AsyncClient` supports connection pooling as a long-lived instance (held in app lifespan). `requests` is synchronous only — it would block the event loop. `aiohttp` is async-only with a slightly more verbose API.

### testcontainers-python for Integration Tests
Mocking the repository means integration tests only verify use case logic — they would never catch a bug in the FTS SQL, the generated column, or the GIN index. `testcontainers` spins up real PostgreSQL and Redis containers, making tests genuinely end-to-end. Trade-off: ~10s container startup overhead and Docker required in CI.

### JSON Logging + Request ID Middleware
`python-json-logger` formats every log record as a JSON object. All records include `timestamp`, `level`, `message`, `request_id`, `service`, and `version`. A `ContextVar` stores the request ID for the lifetime of each async request, so any logger at any layer (use case, repository, client) can include it without explicit parameter passing. JSON logs are indexable by log aggregation services (Datadog, Loki, CloudWatch).

### Non-root Docker User
Running as root inside a container means a compromised process has root privileges, potentially enabling host escape in some configurations. `useradd --uid 1001 appuser` in the Dockerfile runtime stage ensures the application process has minimal privileges. This is standard practice flagged by container security scanners (Trivy, Snyk).

### pyproject.toml vs requirements.txt
`pyproject.toml` (PEP 517/518/621) is the modern Python standard. It consolidates project metadata, production dependencies (with version lower-bounds), dev/test dependencies (in `[project.optional-dependencies.dev]`), and tool configuration (pytest, ruff, mypy) in one file. `requirements.txt` alone cannot separate dev from prod dependencies cleanly and lacks tool configuration support.

---

## AI Assistance Declaration

As per Portcast's assignment instructions:

**AI-assisted sections:**
- Boilerplate code for Pydantic schema definitions (`src/api/schemas.py`)
- Alembic `env.py` async migration pattern
- `python-json-logger` configuration in `main.py`
- Initial structure of integration test fixtures in `tests/conftest.py`

**Written from own thought process:**
- Architecture decisions and layer separation (domain → application → infrastructure → api)
- Database schema design: choosing `GENERATED ALWAYS AS` for `tsvector` over trigger-based updates, and the rationale for a GIN index
- Stop words filtering decision and implementation (`src/core/stop_words.py`)
- SQL word frequency aggregation using `regexp_split_to_table` (the Python Counter alternative was explicitly rejected)
- Cache key versioning strategy (`dict:v1:{word}`) for namespace invalidation
- Graceful Redis degradation pattern in `GetDictionaryUseCase`
- Retry strategy: distinguishing retryable errors (network, 5xx) from non-retryable ones (404) in `dictionary_client.py`
- `asyncio.gather` for parallel dictionary API calls
- `testcontainers` choice over mocked DB for integration tests
- All technical decision rationale documented in this README
