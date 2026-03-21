"""Integration tests for POST /fetch.

Uses real PostgreSQL (testcontainers). The MetaphorsumClient is replaced with
a fake so no external HTTP call is made during testing.
"""

import pytest
from httpx import AsyncClient

from tests.conftest import FailingTextFetcher, FakeTextFetcher


@pytest.mark.integration
class TestFetchEndpoint:
    async def test_returns_201_with_paragraph(self, async_client: AsyncClient) -> None:
        response = await async_client.post("/fetch")
        assert response.status_code == 201
        body = response.json()
        assert "paragraph" in body
        assert "content" in body["paragraph"]
        assert body["paragraph"]["word_count"] > 0

    async def test_response_has_request_id_header(self, async_client: AsyncClient) -> None:
        response = await async_client.post("/fetch")
        assert "x-request-id" in response.headers

    async def test_each_call_stores_new_paragraph(self, async_client: AsyncClient) -> None:
        r1 = await async_client.post("/fetch")
        r2 = await async_client.post("/fetch")
        assert r1.status_code == 201
        assert r2.status_code == 201
        id1 = r1.json()["paragraph"]["id"]
        id2 = r2.json()["paragraph"]["id"]
        assert id1 != id2

    async def test_word_count_matches_content(self, async_client: AsyncClient) -> None:
        response = await async_client.post("/fetch")
        body = response.json()
        content: str = body["paragraph"]["content"]
        reported_count: int = body["paragraph"]["word_count"]
        actual_count = len(content.split())
        assert reported_count == actual_count

    async def test_returns_503_when_fetcher_unavailable(
        self, integration_app, async_client: AsyncClient
    ) -> None:
        """Verify the endpoint degrades to 503 when the upstream is unreachable."""
        original = integration_app.state.text_fetcher
        integration_app.state.text_fetcher = FailingTextFetcher()
        try:
            response = await async_client.post("/fetch")
        finally:
            integration_app.state.text_fetcher = original

        assert response.status_code == 503
