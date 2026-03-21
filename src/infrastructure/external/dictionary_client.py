import logging

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.core.config import settings
from src.domain.entities import DictionaryEntry, WordDefinition
from src.domain.interfaces import DictionaryPort

logger = logging.getLogger(__name__)


def _parse_entry(data: list[dict]) -> DictionaryEntry:
    """Parse dictionaryapi.dev JSON response into a DictionaryEntry.

    Response structure:
      [{ "word": "...", "phonetic": "...", "phonetics": [...],
         "meanings": [{ "partOfSpeech": "...", "definitions": [
             { "definition": "...", "example": "..." }
         ]}]
      }]
    """
    top = data[0]
    word: str = top.get("word", "")

    # Prefer top-level phonetic; fall back to first non-empty phonetics entry.
    phonetic: str | None = top.get("phonetic") or None
    if not phonetic:
        for p in top.get("phonetics", []):
            if p.get("text"):
                phonetic = p["text"]
                break

    definitions: list[WordDefinition] = []
    for meaning in top.get("meanings", []):
        pos: str = meaning.get("partOfSpeech", "")
        for defn in meaning.get("definitions", []):
            definitions.append(
                WordDefinition(
                    part_of_speech=pos,
                    definition=defn.get("definition", ""),
                    example=defn.get("example") or None,
                )
            )

    return DictionaryEntry(word=word, phonetic=phonetic, definitions=definitions)


class DictionaryApiClient(DictionaryPort):
    """Fetches word definitions from dictionaryapi.dev.

    404 responses are NOT retried — they are deterministic ("word not found").
    Network errors and 5xx responses are retried with exponential backoff.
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
    async def _fetch(self, word: str) -> httpx.Response:
        url = f"{settings.DICTIONARY_API_BASE_URL}/{word}"
        response = await self._client.get(
            url,
            timeout=settings.DICTIONARY_API_TIMEOUT_SECONDS,
        )
        # Only raise on non-404 error codes (404 = word not found, not retried).
        if response.status_code != 404:
            response.raise_for_status()
        return response

    async def get_definition(self, word: str) -> DictionaryEntry | None:
        try:
            response = await self._fetch(word)
        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as exc:
            logger.warning("Dictionary API unreachable for word=%s: %s", word, exc)
            return None
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "Dictionary API HTTP %s for word=%s",
                exc.response.status_code,
                word,
            )
            return None

        if response.status_code == 404:
            logger.debug("Word not found in dictionary: %s", word)
            return None

        try:
            data = response.json()
            return _parse_entry(data)
        except Exception as exc:
            logger.warning("Failed to parse dictionary response for word=%s: %s", word, exc)
            return None
