from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from src.core.config import settings
from src.domain.entities import SearchOperator


class SearchRequest(BaseModel):
    words: list[str] = Field(..., min_length=1, description="Words to search for")
    operator: SearchOperator = SearchOperator.AND
    page: int = Field(default=1, ge=1, description="Page number (1-indexed)")
    page_size: int = Field(
        default=settings.SEARCH_DEFAULT_PAGE_SIZE,
        ge=1,
        le=settings.SEARCH_MAX_PAGE_SIZE,
        description=f"Results per page (max {settings.SEARCH_MAX_PAGE_SIZE})",
    )

    @field_validator("words", mode="before")
    @classmethod
    def normalize_words(cls, v: list[str]) -> list[str]:
        cleaned = [w.strip().lower() for w in v if w.strip()]
        if not cleaned:
            raise ValueError("words must contain at least one non-empty string")
        return cleaned


class ParagraphResponse(BaseModel):
    id: UUID
    content: str
    word_count: int
    fetched_at: datetime
    created_at: datetime


class FetchResponse(BaseModel):
    paragraph: ParagraphResponse
    message: str = "Paragraph fetched and stored successfully"


class SearchResponse(BaseModel):
    results: list[ParagraphResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class WordDefinitionResponse(BaseModel):
    part_of_speech: str
    definition: str
    example: str | None = None


class DictionaryEntryResponse(BaseModel):
    word: str
    phonetic: str | None = None
    frequency: int
    definitions: list[WordDefinitionResponse]


class DictionaryResponse(BaseModel):
    entries: list[DictionaryEntryResponse]
    total_words_analyzed: int


class HealthResponse(BaseModel):
    status: Literal["healthy", "degraded", "unhealthy"]
    version: str
    database: Literal["ok", "error"]
    cache: Literal["ok", "unavailable"]


class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None
    request_id: str | None = None
