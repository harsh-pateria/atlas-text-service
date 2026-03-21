"""Integration tests for GET /health.

Three scenarios are covered:
- healthy  : DB + Redis both up  → 200 status="healthy"
- degraded : Redis unavailable   → 200 status="degraded"
- unhealthy: DB unavailable      → 503 status="unhealthy"
"""

import pytest
from unittest.mock import AsyncMock
from httpx import AsyncClient

from src.api.dependencies import get_db_session
from tests.conftest import FakeCache


@pytest.mark.integration
class TestHealthEndpoint:
    async def test_healthy_when_all_services_up(self, async_client: AsyncClient) -> None:
        response = await async_client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "healthy"
        assert body["database"] == "ok"
        assert body["cache"] == "ok"

    async def test_degraded_when_redis_unavailable(
        self, integration_app, async_client: AsyncClient
    ) -> None:
        """Redis down should return 200 with status=degraded, not 503."""
        original_cache = integration_app.state.redis_cache
        integration_app.state.redis_cache = FakeCache(available=False)
        try:
            response = await async_client.get("/health")
        finally:
            integration_app.state.redis_cache = original_cache

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "degraded"
        assert body["database"] == "ok"
        assert body["cache"] == "unavailable"

    async def test_unhealthy_when_database_down(
        self, integration_app, async_client: AsyncClient
    ) -> None:
        """DB failure should return 503 with status=unhealthy."""
        # Save the existing override set by integration_app fixture.
        existing_override = integration_app.dependency_overrides.get(get_db_session)

        async def broken_db_session():
            """Yields a mock session whose execute() always raises."""
            mock_session = AsyncMock()
            mock_session.execute.side_effect = Exception("Connection refused (test)")
            yield mock_session

        integration_app.dependency_overrides[get_db_session] = broken_db_session
        try:
            response = await async_client.get("/health")
        finally:
            # Restore original override so subsequent tests are unaffected.
            if existing_override is not None:
                integration_app.dependency_overrides[get_db_session] = existing_override
            else:
                del integration_app.dependency_overrides[get_db_session]

        assert response.status_code == 503
        body = response.json()
        assert body["detail"]["status"] == "unhealthy"
        assert body["detail"]["database"] == "error"
