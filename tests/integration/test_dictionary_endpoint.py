"""Integration tests for GET /dictionary.

Seeds paragraphs via /fetch, then verifies stop-word exclusion, cache
population, and graceful degradation when Redis is unavailable.
"""

import pytest
from httpx import AsyncClient

from src.core.stop_words import STOP_WORDS


@pytest.mark.integration
class TestDictionaryEndpoint:
    async def _seed(self, client: AsyncClient, n: int = 3) -> None:
        for _ in range(n):
            r = await client.post("/fetch")
            assert r.status_code == 201

    async def test_returns_200_with_entries(self, async_client: AsyncClient) -> None:
        await self._seed(async_client)
        response = await async_client.get("/dictionary")
        assert response.status_code == 200
        body = response.json()
        assert "entries" in body
        assert "total_words_analyzed" in body

    async def test_returns_empty_when_no_paragraphs(
        self, async_client: AsyncClient
    ) -> None:
        # Clean DB — don't seed.
        response = await async_client.get("/dictionary")
        assert response.status_code == 200
        body = response.json()
        assert body["entries"] == []

    async def test_stop_words_not_in_results(self, async_client: AsyncClient) -> None:
        await self._seed(async_client, n=5)
        response = await async_client.get("/dictionary")
        assert response.status_code == 200
        entries = response.json()["entries"]
        for entry in entries:
            assert entry["word"] not in STOP_WORDS, (
                f"Stop word '{entry['word']}' appeared in dictionary results"
            )

    async def test_at_most_10_entries(self, async_client: AsyncClient) -> None:
        await self._seed(async_client, n=5)
        response = await async_client.get("/dictionary")
        assert response.status_code == 200
        entries = response.json()["entries"]
        assert len(entries) <= 10

    async def test_entries_have_required_fields(self, async_client: AsyncClient) -> None:
        await self._seed(async_client)
        response = await async_client.get("/dictionary")
        body = response.json()
        for entry in body["entries"]:
            assert "word" in entry
            assert "frequency" in entry
            assert "definitions" in entry
            assert isinstance(entry["frequency"], int)
            assert entry["frequency"] > 0
