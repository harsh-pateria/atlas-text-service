import math
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.stop_words import STOP_WORDS
from src.domain.entities import Paragraph, SearchOperator, WordFrequency
from src.domain.interfaces import ParagraphRepositoryPort
from src.infrastructure.database.models import ParagraphModel


class PostgresParagraphRepository(ParagraphRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, paragraph: Paragraph) -> Paragraph:
        model = ParagraphModel(
            content=paragraph.content,
            word_count=paragraph.word_count,
            fetched_at=paragraph.fetched_at,
        )
        self._session.add(model)
        await self._session.flush()
        await self._session.refresh(model)

        return Paragraph(
            id=model.id,
            content=model.content,
            word_count=model.word_count,
            fetched_at=model.fetched_at,
            created_at=model.created_at,
        )

    async def search(
        self,
        words: list[str],
        operator: SearchOperator,
        page: int,
        page_size: int,
    ) -> tuple[list[Paragraph], int]:
        # Sanitize words: keep only alphanumeric tokens to prevent tsquery injection.
        clean_words = [w for w in words if w.isalpha()]
        if not clean_words:
            return [], 0

        joiner = " & " if operator == SearchOperator.AND else " | "
        tsquery_str = joiner.join(clean_words)

        # Build the WHERE clause using PostgreSQL's @@ operator.
        where_clause = text(
            "search_vector @@ to_tsquery('english', :q)"
        ).bindparams(q=tsquery_str)

        # COUNT query for pagination metadata.
        count_stmt = select(func.count()).select_from(ParagraphModel).where(where_clause)
        total: int = (await self._session.execute(count_stmt)).scalar_one()

        if total == 0:
            return [], 0

        offset = (page - 1) * page_size
        data_stmt = (
            select(ParagraphModel)
            .where(where_clause)
            .order_by(ParagraphModel.created_at.desc())
            .limit(page_size)
            .offset(offset)
        )
        rows = (await self._session.execute(data_stmt)).scalars().all()

        paragraphs = [
            Paragraph(
                id=row.id,
                content=row.content,
                word_count=row.word_count,
                fetched_at=row.fetched_at,
                created_at=row.created_at,
            )
            for row in rows
        ]
        return paragraphs, total

    async def get_top_word_frequencies(self, limit: int) -> list[WordFrequency]:
        """Compute word frequency entirely in SQL using regexp_split_to_table.

        This avoids loading all paragraph content into Python memory and
        delegates the aggregation to PostgreSQL's set-based engine.
        Stop words are filtered via a SQL NOT IN clause with bind parameters.
        """
        stop_words_tuple = tuple(STOP_WORDS)

        stmt = text(
            """
            SELECT word, COUNT(*) AS frequency
            FROM paragraphs,
                 regexp_split_to_table(lower(content), '[^a-z]+') AS word
            WHERE length(word) > 2
              AND word != ALL(:stop_words)
            GROUP BY word
            ORDER BY frequency DESC
            LIMIT :lim
            """
        ).bindparams(stop_words=list(stop_words_tuple), lim=limit)

        result = await self._session.execute(stmt)
        rows = result.fetchall()

        return [WordFrequency(word=row[0], count=row[1]) for row in rows]


def total_pages(total: int, page_size: int) -> int:
    return math.ceil(total / page_size) if total > 0 else 0
