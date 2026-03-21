from collections.abc import AsyncGenerator

import httpx
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.application.use_cases import (
    FetchParagraphUseCase,
    GetDictionaryUseCase,
    SearchParagraphsUseCase,
)
from src.infrastructure.cache.redis_client import RedisCache
from src.infrastructure.database.repository import PostgresParagraphRepository
from src.infrastructure.database.session import AsyncSessionLocal
from src.infrastructure.external.dictionary_client import DictionaryApiClient
from src.infrastructure.external.metaphorpsum_client import MetaphorsumClient


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a DB session per request; commit on success, rollback on error."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Singletons — read from app.state (initialised in main.py lifespan).
# ---------------------------------------------------------------------------

def get_redis_cache(request: Request) -> RedisCache:
    return request.app.state.redis_cache


def get_text_fetcher(request: Request) -> MetaphorsumClient:
    return request.app.state.text_fetcher


def get_dictionary_client(request: Request) -> DictionaryApiClient:
    return request.app.state.dictionary_client


# ---------------------------------------------------------------------------
# Use case factories — composed from the above primitives.
# ---------------------------------------------------------------------------

from fastapi import Depends  # noqa: E402  (avoid circular at top-level)


async def get_paragraph_repository(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresParagraphRepository:
    return PostgresParagraphRepository(session)


async def get_fetch_use_case(
    text_fetcher: MetaphorsumClient = Depends(get_text_fetcher),
    repo: PostgresParagraphRepository = Depends(get_paragraph_repository),
) -> FetchParagraphUseCase:
    return FetchParagraphUseCase(text_fetcher, repo)


async def get_search_use_case(
    repo: PostgresParagraphRepository = Depends(get_paragraph_repository),
) -> SearchParagraphsUseCase:
    return SearchParagraphsUseCase(repo)


async def get_dictionary_use_case(
    repo: PostgresParagraphRepository = Depends(get_paragraph_repository),
    dict_client: DictionaryApiClient = Depends(get_dictionary_client),
    cache: RedisCache = Depends(get_redis_cache),
) -> GetDictionaryUseCase:
    return GetDictionaryUseCase(repo, dict_client, cache)
