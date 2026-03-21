# ── Stage 1: builder ──────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency spec first for better layer caching.
COPY pyproject.toml ./

# Install core dependencies into the system Python (builder stage only).
RUN pip install --upgrade pip && \
    pip install --no-cache-dir .

# ── Stage 1b: test-builder (core + dev deps) ──────────────────────────────────
FROM builder AS test-builder

RUN pip install --no-cache-dir ".[dev]"

# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

WORKDIR /app

# Install only runtime system libs needed by asyncpg / psycopg.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder stage.
COPY --from=builder /usr/local/lib/python3.12/site-packages/ /usr/local/lib/python3.12/site-packages/
COPY --from=builder /usr/local/bin/ /usr/local/bin/

# Copy application source and entrypoint.
COPY src/ ./src/
COPY main.py alembic.ini entrypoint.sh ./

# Create non-root user (UID 1001) — running as root inside a container
# widens the blast radius if the process is compromised.
RUN useradd --uid 1001 --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app && \
    chmod +x /app/entrypoint.sh

USER appuser

EXPOSE 8000

ENTRYPOINT ["/bin/bash", "./entrypoint.sh"]

# ── Stage 3: test runner ───────────────────────────────────────────────────────
FROM python:3.12-slim AS test-runner

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy core + dev packages from test-builder.
COPY --from=test-builder /usr/local/lib/python3.12/site-packages/ /usr/local/lib/python3.12/site-packages/
COPY --from=test-builder /usr/local/bin/ /usr/local/bin/

# Copy full source tree (src + tests).
COPY src/ ./src/
COPY tests/ ./tests/
COPY main.py alembic.ini pyproject.toml ./

# Run as non-root.
RUN useradd --uid 1001 --create-home appuser && chown -R appuser:appuser /app
USER appuser

ENTRYPOINT ["python", "-m", "pytest"]
CMD ["tests/unit/", "-v", "--tb=short"]
