from abc import ABC, abstractmethod

from src.domain.entities import (
    DictionaryEntry,
    Paragraph,
    SearchOperator,
    WordFrequency,
)


class ParagraphRepositoryPort(ABC):
    @abstractmethod
    async def save(self, paragraph: Paragraph) -> Paragraph:
        """Persist a paragraph and return it with DB-generated fields populated."""

    @abstractmethod
    async def search(
        self,
        words: list[str],
        operator: SearchOperator,
        page: int,
        page_size: int,
    ) -> tuple[list[Paragraph], int]:
        """Full-text search paragraphs. Returns (results, total_count)."""

    @abstractmethod
    async def get_top_word_frequencies(self, limit: int) -> list[WordFrequency]:
        """Return top `limit` words by frequency, excluding stop words."""


class TextFetcherPort(ABC):
    @abstractmethod
    async def fetch_paragraph(self) -> str:
        """Fetch a raw paragraph string from the external source."""


class DictionaryPort(ABC):
    @abstractmethod
    async def get_definition(self, word: str) -> DictionaryEntry | None:
        """Return definition for a word, or None if not found."""


class CachePort(ABC):
    @abstractmethod
    async def get(self, key: str) -> str | None:
        """Return cached string value, or None on miss."""

    @abstractmethod
    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        """Store a string value with TTL."""

    @abstractmethod
    async def is_available(self) -> bool:
        """Return True if the cache backend is reachable."""
