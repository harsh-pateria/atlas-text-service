import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.dependencies import (
    get_db_session,
    get_dictionary_use_case,
    get_fetch_use_case,
    get_redis_cache,
    get_search_use_case,
)
from src.api.limiter import limiter
from src.api.schemas import (
    DictionaryEntryResponse,
    DictionaryResponse,
    ErrorResponse,
    FetchResponse,
    HealthResponse,
    ParagraphResponse,
    SearchRequest,
    SearchResponse,
)
from src.application.use_cases import (
    FetchParagraphUseCase,
    GetDictionaryUseCase,
    SearchParagraphsUseCase,
)
from src.core.config import settings
from src.domain.entities import (
    DomainValidationError,
    ExternalServiceUnavailableError,
    Paragraph,
)
from src.infrastructure.cache.redis_client import RedisCache
from src.infrastructure.database.repository import total_pages

logger = logging.getLogger(__name__)

router = APIRouter()

# Hard upper bounds on how long we wait for external calls.
# These cover the tenacity retry window so a single hung upstream
# cannot occupy a worker indefinitely.
_FETCH_TIMEOUT_SECONDS = 45.0       # metaphorpsum: 30 s × 1 retry + buffer
_DICTIONARY_TIMEOUT_SECONDS = 20.0  # dictionaryapi.dev: 10 s parallel + buffer


def _paragraph_to_response(p: Paragraph) -> ParagraphResponse:
    if p.id is None:
        raise RuntimeError(f"Saved paragraph is missing id: {p!r}")
    if p.created_at is None:
        raise RuntimeError(f"Saved paragraph is missing created_at: {p!r}")
    return ParagraphResponse(
        id=p.id,
        content=p.content,
        word_count=p.word_count,
        fetched_at=p.fetched_at,
        created_at=p.created_at,
    )


@router.post(
    "/fetch",
    response_model=FetchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Fetch and store a paragraph",
    responses={
        429: {"description": "Rate limit exceeded"},
        503: {"model": ErrorResponse},
        504: {"description": "Upstream service timed out"},
    },
)
@limiter.limit("10/minute")
async def fetch_paragraph(
    request: Request,
    use_case: FetchParagraphUseCase = Depends(get_fetch_use_case),
) -> FetchResponse:
    """Fetch one paragraph (50 sentences) from metaphorpsum.com, persist it,
    and return it. Each call stores a new paragraph.

    Rate limited to 10 requests per minute per IP to protect the upstream
    metaphorpsum.com service.
    """
    try:
        paragraph = await asyncio.wait_for(
            use_case.execute(), timeout=_FETCH_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Upstream text service did not respond in time.",
        )
    except ExternalServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return FetchResponse(paragraph=_paragraph_to_response(paragraph))


@router.post(
    "/search",
    response_model=SearchResponse,
    status_code=status.HTTP_200_OK,
    summary="Search stored paragraphs",
    responses={
        422: {"model": ErrorResponse},
        429: {"description": "Rate limit exceeded"},
    },
)
@limiter.limit("60/minute")
async def search_paragraphs(
    request: Request,
    body: SearchRequest,
    use_case: SearchParagraphsUseCase = Depends(get_search_use_case),
) -> SearchResponse:
    """Search paragraphs using full-text search.

    - **words**: one or more search terms.
    - **operator**: `AND` (all words must appear) or `OR` (any word suffices).
    - **page** / **page_size**: pagination controls.
    """
    try:
        paragraphs, total = await use_case.execute(
            words=body.words,
            operator=body.operator,
            page=body.page,
            page_size=body.page_size,
        )
    except DomainValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return SearchResponse(
        results=[_paragraph_to_response(p) for p in paragraphs],
        total=total,
        page=body.page,
        page_size=body.page_size,
        total_pages=total_pages(total, body.page_size),
    )


@router.get(
    "/dictionary",
    response_model=DictionaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get definitions for top-10 frequent words",
    responses={
        429: {"description": "Rate limit exceeded"},
        504: {"description": "Upstream service timed out"},
    },
)
@limiter.limit("20/minute")
async def get_dictionary(
    request: Request,
    use_case: GetDictionaryUseCase = Depends(get_dictionary_use_case),
) -> DictionaryResponse:
    """Returns definitions for the top-10 most frequent (non-stop) words
    across all stored paragraphs. Definitions are fetched from dictionaryapi.dev
    and cached in Redis for 24 hours."""
    try:
        pairs = await asyncio.wait_for(
            use_case.execute(), timeout=_DICTIONARY_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Dictionary service did not respond in time.",
        )

    entries: list[DictionaryEntryResponse] = []
    for wf, entry in pairs:
        entries.append(
            DictionaryEntryResponse(
                word=wf.word,
                frequency=wf.count,
                phonetic=entry.phonetic if entry else None,
                definitions=[
                    {"part_of_speech": d.part_of_speech, "definition": d.definition, "example": d.example}  # type: ignore[arg-type]
                    for d in (entry.definitions if entry else [])
                ],
            )
        )

    return DictionaryResponse(
        entries=entries,
        total_words_analyzed=len(pairs),
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
    responses={
        503: {"model": HealthResponse},
        429: {"description": "Rate limit exceeded"},
    },
)
@limiter.limit("120/minute")
async def health_check(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    cache: RedisCache = Depends(get_redis_cache),
) -> HealthResponse:
    """Returns the health of the service and its dependencies."""
    # Verify DB connectivity
    db_status: str = "ok"
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("Health check DB failure: %s", exc)
        db_status = "error"

    cache_status = "ok" if await cache.is_available() else "unavailable"

    if db_status == "error":
        overall = "unhealthy"
    elif cache_status == "unavailable":
        overall = "degraded"
    else:
        overall = "healthy"

    response = HealthResponse(
        status=overall,  # type: ignore[arg-type]
        version=settings.APP_VERSION,
        database=db_status,  # type: ignore[arg-type]
        cache=cache_status,  # type: ignore[arg-type]
    )

    if overall == "unhealthy":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=response.model_dump(),
        )

    return response
