from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from uuid import UUID


class SearchOperator(str, Enum):
    AND = "AND"
    OR = "OR"


@dataclass
class WordDefinition:
    part_of_speech: str
    definition: str
    example: str | None = None


@dataclass
class DictionaryEntry:
    word: str
    definitions: list[WordDefinition] = field(default_factory=list)
    phonetic: str | None = None


@dataclass
class WordFrequency:
    word: str
    count: int


@dataclass
class Paragraph:
    content: str
    word_count: int
    fetched_at: datetime
    id: UUID | None = None
    created_at: datetime | None = None


class ExternalServiceUnavailableError(Exception):
    """Raised when an external HTTP service fails after all retries."""

    def __init__(self, service: str, reason: str) -> None:
        self.service = service
        self.reason = reason
        super().__init__(f"{service} unavailable: {reason}")


class DomainValidationError(Exception):
    """Raised when domain-level input validation fails."""
