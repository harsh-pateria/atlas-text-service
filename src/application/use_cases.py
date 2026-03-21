import asyncio
import json
import logging
from datetime import datetime, timezone

from src.core.config import settings
from src.domain.entities import (
    DictionaryEntry,
    DomainValidationError,
    Paragraph,
    SearchOperator,
    WordFrequency,
)
from src.domain.interfaces import (
    CachePort,
    DictionaryPort,
    ParagraphRepositoryPort,
    TextFetcherPort,
)

logger = logging.getLogger(__name__)

# Cache key version — bump this to invalidate all cached definitions
# without needing a Redis FLUSHDB.
_CACHE_KEY_VERSION = "v1"
# Sentinel TTL for "word not found" entries — shorter than full definitions
# so we retry faster if the word later appears in the dictionary.
_NOT_FOUND_TTL = 3600  # 1 hour
_NOT_FOUND_SENTINEL = "__NOT_FOUND__"


def _cache_key(word: str) -> str:
    return f"dict:{_CACHE_KEY_VERSION}:{word}"


class FetchParagraphUseCase:
    """Fetches a paragraph from the external source, stores it, returns it."""

    def __init__(
        self,
        text_fetcher: TextFetcherPort,
        paragraph_repo: ParagraphRepositoryPort,
    ) -> None:
        self._text_fetcher = text_fetcher
        self._repo = paragraph_repo

    async def execute(self) -> Paragraph:
        raw_text = await self._text_fetcher.fetch_paragraph()

        word_count = len(raw_text.split())

        paragraph = Paragraph(
            content=raw_text,
            word_count=word_count,
            fetched_at=datetime.now(tz=timezone.utc),
        )
        saved = await self._repo.save(paragraph)
        logger.info("Stored paragraph id=%s word_count=%d", saved.id, saved.word_count)
        return saved


class SearchParagraphsUseCase:
    """Searches stored paragraphs using PostgreSQL FTS with AND/OR logic."""

    def __init__(self, paragraph_repo: ParagraphRepositoryPort) -> None:
        self._repo = paragraph_repo

    async def execute(
        self,
        words: list[str],
        operator: SearchOperator,
        page: int,
        page_size: int,
    ) -> tuple[list[Paragraph], int]:
        # Normalize words
        clean = [w.strip().lower() for w in words if w.strip()]
        if not clean:
            raise DomainValidationError("At least one non-empty search word is required.")

        return await self._repo.search(clean, operator, page, page_size)


class GetDictionaryUseCase:
    """Returns definitions for the top-N most frequent words in the DB.

    Cache strategy:
      - Check Redis before calling dictionaryapi.dev.
      - All cache-miss words are fetched in parallel via asyncio.gather.
      - Redis unavailability degrades gracefully — the endpoint still works,
        just slower (no caching for that request).
      - "Word not found" (404) responses are cached with a shorter TTL to
        avoid hammering the API with repeated lookups for the same missing word.
    """

    def __init__(
        self,
        paragraph_repo: ParagraphRepositoryPort,
        dictionary_client: DictionaryPort,
        cache: CachePort,
    ) -> None:
        self._repo = paragraph_repo
        self._dict_client = dictionary_client
        self._cache = cache

    async def execute(self) -> list[tuple[WordFrequency, DictionaryEntry | None]]:
        top_words = await self._repo.get_top_word_frequencies(
            limit=settings.TOP_WORDS_COUNT
        )
        if not top_words:
            return []

        cache_available = await self._cache.is_available()

        # Try to satisfy as many words as possible from cache first.
        results: dict[str, DictionaryEntry | None] = {}
        cache_miss_words: list[WordFrequency] = []

        if cache_available:
            for wf in top_words:
                cached = await self._cache.get(_cache_key(wf.word))
                if cached is not None:
                    if cached == _NOT_FOUND_SENTINEL:
                        results[wf.word] = None
                    else:
                        results[wf.word] = _deserialize_entry(cached)
                else:
                    cache_miss_words.append(wf)
        else:
            logger.warning("Redis unavailable — fetching definitions without cache")
            cache_miss_words = top_words

        # Fetch all cache-miss definitions in parallel.
        # return_exceptions=True prevents one failed lookup from cancelling the
        # remaining parallel fetches — partial results are still returned.
        if cache_miss_words:
            fetched = await asyncio.gather(
                *[self._dict_client.get_definition(wf.word) for wf in cache_miss_words],
                return_exceptions=True,
            )
            for wf, entry_or_exc in zip(cache_miss_words, fetched):
                if isinstance(entry_or_exc, BaseException):
                    logger.warning(
                        "Failed to fetch definition for word=%s: %s",
                        wf.word,
                        entry_or_exc,
                    )
                    results[wf.word] = None
                    continue
                entry = entry_or_exc  # DictionaryEntry | None
                results[wf.word] = entry
                if cache_available:
                    if entry is not None:
                        await self._cache.set(
                            _cache_key(wf.word),
                            _serialize_entry(entry),
                            settings.REDIS_TTL_SECONDS,
                        )
                    else:
                        # Cache the "not found" sentinel with a shorter TTL.
                        await self._cache.set(
                            _cache_key(wf.word),
                            _NOT_FOUND_SENTINEL,
                            _NOT_FOUND_TTL,
                        )

        return [(wf, results.get(wf.word)) for wf in top_words]


# ---------------------------------------------------------------------------
# Serialisation helpers — JSON only, never pickle.
# ---------------------------------------------------------------------------

def _serialize_entry(entry: DictionaryEntry) -> str:
    return json.dumps(
        {
            "word": entry.word,
            "phonetic": entry.phonetic,
            "definitions": [
                {
                    "part_of_speech": d.part_of_speech,
                    "definition": d.definition,
                    "example": d.example,
                }
                for d in entry.definitions
            ],
        }
    )


def _deserialize_entry(raw: str) -> DictionaryEntry:
    from src.domain.entities import WordDefinition

    data = json.loads(raw)
    return DictionaryEntry(
        word=data["word"],
        phonetic=data.get("phonetic"),
        definitions=[
            WordDefinition(
                part_of_speech=d["part_of_speech"],
                definition=d["definition"],
                example=d.get("example"),
            )
            for d in data.get("definitions", [])
        ],
    )
