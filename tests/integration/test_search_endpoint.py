"""Integration tests for POST /search.

Seeds paragraphs directly via /fetch (with fake text fetcher) then exercises
AND/OR search logic against real PostgreSQL FTS.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.integration
class TestSearchEndpoint:
    async def _seed(self, client: AsyncClient, n: int = 1) -> list[dict]:
        """Fetch `n` paragraphs into the DB and return their JSON bodies."""
        paragraphs = []
        for _ in range(n):
            r = await client.post("/fetch")
            assert r.status_code == 201
            paragraphs.append(r.json()["paragraph"])
        return paragraphs

    async def test_returns_200_with_empty_results_when_no_match(
        self, async_client: AsyncClient
    ) -> None:
        await self._seed(async_client)
        response = await async_client.post(
            "/search",
            json={"words": ["zzzyyyxxx"], "operator": "OR"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 0
        assert body["results"] == []
        assert body["total_pages"] == 0

    async def test_or_search_returns_paragraphs_with_any_word(
        self, async_client: AsyncClient
    ) -> None:
        await self._seed(async_client, n=2)
        # The fake fetcher text contains "alpha" so this should match.
        response = await async_client.post(
            "/search",
            json={"words": ["alpha"], "operator": "OR"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["total"] >= 1

    async def test_and_search_requires_all_words(
        self, async_client: AsyncClient
    ) -> None:
        await self._seed(async_client)
        # "alpha" exists but "zzzyyyxxx" never will — AND should return 0.
        response = await async_client.post(
            "/search",
            json={"words": ["alpha", "zzzyyyxxx"], "operator": "AND"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 0

    async def test_pagination_fields_present(self, async_client: AsyncClient) -> None:
        await self._seed(async_client)
        response = await async_client.post(
            "/search",
            json={"words": ["alpha"], "operator": "OR", "page": 1, "page_size": 5},
        )
        assert response.status_code == 200
        body = response.json()
        assert "total" in body
        assert "page" in body
        assert "page_size" in body
        assert "total_pages" in body
        assert body["page"] == 1
        assert body["page_size"] == 5

    async def test_invalid_operator_returns_422(
        self, async_client: AsyncClient
    ) -> None:
        response = await async_client.post(
            "/search",
            json={"words": ["hello"], "operator": "XOR"},
        )
        assert response.status_code == 422

    async def test_empty_words_returns_422(self, async_client: AsyncClient) -> None:
        response = await async_client.post(
            "/search",
            json={"words": []},
        )
        assert response.status_code == 422
