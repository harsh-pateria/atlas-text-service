"""Unit tests for all three use cases.

All external ports (repository, fetcher, dictionary, cache) are replaced
with fakes or mocks — no DB or network calls are made.
"""

import pytest

from src.application.use_cases import (
    FetchParagraphUseCase,
    GetDictionaryUseCase,
    SearchParagraphsUseCase,
    _cache_key,
    _NOT_FOUND_SENTINEL,
    _serialize_entry,
)
from src.domain.entities import (
    DictionaryEntry,
    DomainValidationError,
    ExternalServiceUnavailableError,
    Paragraph,
    SearchOperator,
    WordDefinition,
    WordFrequency,
)
from tests.conftest import FakeCache, FakeDictionaryClient, FakeTextFetcher


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class FakeParagraphRepository:
    """In-memory repository used across use case tests."""

    def __init__(self) -> None:
        self.saved: list[Paragraph] = []
        self._search_result: tuple[list[Paragraph], int] = ([], 0)
        self._frequencies: list[WordFrequency] = []

    async def save(self, paragraph: Paragraph) -> Paragraph:
        import uuid
        from datetime import datetime, timezone
        paragraph.id = uuid.uuid4()
        paragraph.created_at = datetime.now(tz=timezone.utc)
        self.saved.append(paragraph)
        return paragraph

    async def search(self, words, operator, page, page_size):
        return self._search_result

    async def get_top_word_frequencies(self, limit: int) -> list[WordFrequency]:
        return self._frequencies[:limit]


# ---------------------------------------------------------------------------
# FetchParagraphUseCase
# ---------------------------------------------------------------------------

class TestFetchParagraphUseCase:
    async def test_saves_paragraph_and_returns_it(self) -> None:
        repo = FakeParagraphRepository()
        fetcher = FakeTextFetcher("hello world foo bar baz")
        use_case = FetchParagraphUseCase(fetcher, repo)

        result = await use_case.execute()

        assert result.content == "hello world foo bar baz"
        assert result.word_count == 5
        assert len(repo.saved) == 1

    async def test_word_count_computed_correctly(self) -> None:
        text = "one two three four five six"
        repo = FakeParagraphRepository()
        use_case = FetchParagraphUseCase(FakeTextFetcher(text), repo)

        result = await use_case.execute()

        assert result.word_count == 6

    async def test_propagates_external_service_error(self) -> None:
        class FailingFetcher(FakeTextFetcher):
            async def fetch_paragraph(self) -> str:
                raise ExternalServiceUnavailableError("metaphorpsum", "connection refused")

        repo = FakeParagraphRepository()
        use_case = FetchParagraphUseCase(FailingFetcher(), repo)

        with pytest.raises(ExternalServiceUnavailableError):
            await use_case.execute()

        assert len(repo.saved) == 0

    async def test_each_call_saves_a_new_paragraph(self) -> None:
        repo = FakeParagraphRepository()
        use_case = FetchParagraphUseCase(FakeTextFetcher(), repo)

        await use_case.execute()
        await use_case.execute()

        assert len(repo.saved) == 2


# ---------------------------------------------------------------------------
# SearchParagraphsUseCase
# ---------------------------------------------------------------------------

class TestSearchParagraphsUseCase:
    async def test_raises_on_empty_word_list(self) -> None:
        repo = FakeParagraphRepository()
        use_case = SearchParagraphsUseCase(repo)

        with pytest.raises(DomainValidationError):
            await use_case.execute([], SearchOperator.AND, 1, 20)

    async def test_raises_on_whitespace_only_words(self) -> None:
        repo = FakeParagraphRepository()
        use_case = SearchParagraphsUseCase(repo)

        with pytest.raises(DomainValidationError):
            await use_case.execute(["  ", ""], SearchOperator.OR, 1, 20)

    async def test_delegates_to_repository_with_correct_args(self) -> None:
        from datetime import datetime, timezone
        import uuid

        p = Paragraph(
            id=uuid.uuid4(),
            content="hello world",
            word_count=2,
            fetched_at=datetime.now(tz=timezone.utc),
            created_at=datetime.now(tz=timezone.utc),
        )
        repo = FakeParagraphRepository()
        repo._search_result = ([p], 1)
        use_case = SearchParagraphsUseCase(repo)

        results, total = await use_case.execute(["hello"], SearchOperator.OR, 1, 20)

        assert total == 1
        assert results[0].content == "hello world"

    async def test_normalises_words_to_lowercase(self) -> None:
        calls: list[list[str]] = []

        class CapturingRepo(FakeParagraphRepository):
            async def search(self, words, operator, page, page_size):
                calls.append(words)
                return [], 0

        repo = CapturingRepo()
        use_case = SearchParagraphsUseCase(repo)
        await use_case.execute(["Hello", "WORLD"], SearchOperator.AND, 1, 20)

        assert calls[0] == ["hello", "world"]


# ---------------------------------------------------------------------------
# GetDictionaryUseCase
# ---------------------------------------------------------------------------

class TestGetDictionaryUseCase:
    def _make_entry(self, word: str) -> DictionaryEntry:
        return DictionaryEntry(
            word=word,
            phonetic=f"/{word}/",
            definitions=[
                WordDefinition(part_of_speech="noun", definition=f"Definition of {word}")
            ],
        )

    async def test_returns_empty_list_when_no_paragraphs(self) -> None:
        repo = FakeParagraphRepository()
        use_case = GetDictionaryUseCase(repo, FakeDictionaryClient(), FakeCache())

        result = await use_case.execute()

        assert result == []

    async def test_fetches_from_dict_api_on_cache_miss(self) -> None:
        repo = FakeParagraphRepository()
        repo._frequencies = [WordFrequency(word="alpha", count=5)]

        entry = self._make_entry("alpha")
        dict_client = FakeDictionaryClient({"alpha": entry})
        cache = FakeCache()

        use_case = GetDictionaryUseCase(repo, dict_client, cache)
        result = await use_case.execute()

        assert len(result) == 1
        wf, returned_entry = result[0]
        assert wf.word == "alpha"
        assert returned_entry is not None
        assert returned_entry.word == "alpha"

    async def test_uses_cache_on_second_call(self) -> None:
        import json

        repo = FakeParagraphRepository()
        repo._frequencies = [WordFrequency(word="alpha", count=5)]

        entry = self._make_entry("alpha")
        dict_client = FakeDictionaryClient({"alpha": entry})
        cache = FakeCache()

        use_case = GetDictionaryUseCase(repo, dict_client, cache)

        # First call: cache miss → hits dict API → stores in cache.
        await use_case.execute()
        assert cache._store.get(_cache_key("alpha")) is not None

        # Mutate the dict client so it returns nothing.
        dict_client._entries = {}

        # Second call: should use cache, not call dict API.
        result = await use_case.execute()
        wf, returned_entry = result[0]
        assert returned_entry is not None
        assert returned_entry.word == "alpha"

    async def test_graceful_degradation_when_cache_unavailable(self) -> None:
        repo = FakeParagraphRepository()
        repo._frequencies = [WordFrequency(word="alpha", count=5)]

        entry = self._make_entry("alpha")
        dict_client = FakeDictionaryClient({"alpha": entry})
        cache = FakeCache(available=False)

        use_case = GetDictionaryUseCase(repo, dict_client, cache)
        result = await use_case.execute()

        # Should still return the definition — just without caching.
        wf, returned_entry = result[0]
        assert returned_entry is not None

    async def test_none_returned_for_unknown_word(self) -> None:
        repo = FakeParagraphRepository()
        repo._frequencies = [WordFrequency(word="xyzzy", count=3)]

        dict_client = FakeDictionaryClient({})  # word not found
        cache = FakeCache()

        use_case = GetDictionaryUseCase(repo, dict_client, cache)
        result = await use_case.execute()

        wf, returned_entry = result[0]
        assert returned_entry is None
        # Not-found sentinel should be cached.
        assert cache._store.get(_cache_key("xyzzy")) == _NOT_FOUND_SENTINEL
