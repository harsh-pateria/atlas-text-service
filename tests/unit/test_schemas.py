"""Unit tests for Pydantic request/response schemas."""

import pytest
from pydantic import ValidationError

from src.api.schemas import SearchRequest
from src.domain.entities import SearchOperator


class TestSearchRequest:
    def test_valid_request(self) -> None:
        req = SearchRequest(words=["hello", "world"], operator=SearchOperator.OR)
        assert req.words == ["hello", "world"]
        assert req.operator == SearchOperator.OR

    def test_default_operator_is_and(self) -> None:
        req = SearchRequest(words=["test"])
        assert req.operator == SearchOperator.AND

    def test_words_normalised_to_lowercase(self) -> None:
        req = SearchRequest(words=["Hello", "WORLD"])
        assert req.words == ["hello", "world"]

    def test_whitespace_stripped_from_words(self) -> None:
        req = SearchRequest(words=["  hello  ", " world "])
        assert req.words == ["hello", "world"]

    def test_empty_words_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchRequest(words=[])

    def test_whitespace_only_words_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchRequest(words=["  ", ""])

    def test_page_defaults_to_1(self) -> None:
        req = SearchRequest(words=["test"])
        assert req.page == 1

    def test_page_size_defaults_to_20(self) -> None:
        req = SearchRequest(words=["test"])
        assert req.page_size == 20

    def test_page_must_be_positive(self) -> None:
        with pytest.raises(ValidationError):
            SearchRequest(words=["test"], page=0)

    def test_page_size_max_is_100(self) -> None:
        with pytest.raises(ValidationError):
            SearchRequest(words=["test"], page_size=101)

    def test_page_size_min_is_1(self) -> None:
        with pytest.raises(ValidationError):
            SearchRequest(words=["test"], page_size=0)

    def test_invalid_operator_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchRequest(words=["test"], operator="XOR")  # type: ignore[arg-type]
