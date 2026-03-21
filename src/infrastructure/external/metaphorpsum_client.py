import logging

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.core.config import settings
from src.domain.entities import ExternalServiceUnavailableError
from src.domain.interfaces import TextFetcherPort

logger = logging.getLogger(__name__)


class MetaphorsumClient(TextFetcherPort):
    """Fetches a paragraph of metaphor text from metaphorpsum.com.

    Uses tenacity for exponential-backoff retries on transient network errors
    and 5xx responses. The httpx.AsyncClient is held as a long-lived instance
    (managed via FastAPI lifespan) for connection-pool reuse.
    """

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(
            multiplier=1,
            min=settings.HTTP_RETRY_WAIT_MIN_SECONDS,
            max=settings.HTTP_RETRY_WAIT_MAX_SECONDS,
        ),
        retry=retry_if_exception_type(
            (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError)
        ),
        reraise=True,
    )
    async def _fetch(self) -> str:
        response = await self._client.get(
            settings.METAPHORPSUM_URL,
            timeout=settings.METAPHORPSUM_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.text.strip()

    async def fetch_paragraph(self) -> str:
        try:
            text = await self._fetch()
            if not text:
                raise ExternalServiceUnavailableError(
                    "metaphorpsum", "empty response body"
                )
            return text
        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as exc:
            logger.error("metaphorpsum unreachable after retries: %s", exc)
            raise ExternalServiceUnavailableError("metaphorpsum", str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            logger.error("metaphorpsum returned %s", exc.response.status_code)
            raise ExternalServiceUnavailableError(
                "metaphorpsum", f"HTTP {exc.response.status_code}"
            ) from exc
