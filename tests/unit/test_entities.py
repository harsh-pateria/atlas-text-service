"""Unit tests for domain entities and value objects."""

from src.domain.entities import (
    DictionaryEntry,
    DomainValidationError,
    ExternalServiceUnavailableError,
    Paragraph,
    SearchOperator,
    WordDefinition,
    WordFrequency,
)


class TestSearchOperator:
    def test_and_value(self) -> None:
        assert SearchOperator.AND == "AND"

    def test_or_value(self) -> None:
        assert SearchOperator.OR == "OR"

    def test_is_string_enum(self) -> None:
        assert isinstance(SearchOperator.AND, str)


class TestParagraph:
    def test_creation(self) -> None:
        from datetime import datetime, timezone

        now = datetime.now(tz=timezone.utc)
        p = Paragraph(content="hello world", word_count=2, fetched_at=now)
        assert p.content == "hello world"
        assert p.word_count == 2
        assert p.id is None
        assert p.created_at is None


class TestDictionaryEntry:
    def test_creation_with_definitions(self) -> None:
        defn = WordDefinition(part_of_speech="noun", definition="A test definition")
        entry = DictionaryEntry(word="test", phonetic="/tɛst/", definitions=[defn])
        assert entry.word == "test"
        assert len(entry.definitions) == 1

    def test_optional_fields_default_to_none(self) -> None:
        entry = DictionaryEntry(word="test")
        assert entry.phonetic is None
        assert entry.definitions == []


class TestExternalServiceUnavailableError:
    def test_message_contains_service_name(self) -> None:
        exc = ExternalServiceUnavailableError("metaphorpsum", "timeout")
        assert "metaphorpsum" in str(exc)
        assert exc.service == "metaphorpsum"
        assert exc.reason == "timeout"


class TestWordFrequency:
    def test_creation(self) -> None:
        wf = WordFrequency(word="example", count=42)
        assert wf.word == "example"
        assert wf.count == 42
