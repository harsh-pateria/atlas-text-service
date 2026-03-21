import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ParagraphModel(Base):
    """ORM model for the paragraphs table.

    The search_vector column (GENERATED ALWAYS AS tsvector) is intentionally
    omitted from this ORM model. PostgreSQL generated columns cannot receive
    any value in INSERT/UPDATE — not even NULL — so including the column in
    the ORM would cause SQLAlchemy to break the insert.

    Instead, FTS queries reference search_vector directly via raw SQL text()
    clauses in the repository layer. The GIN index on search_vector still
    gets used; SQLAlchemy just never touches the column from the app side.
    """

    __tablename__ = "paragraphs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default="gen_random_uuid()",
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default="now()",
    )
