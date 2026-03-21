"""Initial schema: paragraphs table with FTS generated column and GIN index.

Revision ID: 0001
Revises:
Create Date: 2026-03-20

This migration is hand-written because SQLAlchemy's autogenerate cannot
express PostgreSQL's GENERATED ALWAYS AS stored columns. The tsvector column
and GIN index must be created via raw DDL.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS paragraphs (
            id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            content       TEXT NOT NULL,
            word_count    INTEGER NOT NULL,
            fetched_at    TIMESTAMPTZ NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            search_vector TSVECTOR GENERATED ALWAYS AS (
                              to_tsvector('english', content)
                          ) STORED
        );
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_paragraphs_search_vector
            ON paragraphs USING GIN (search_vector);
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_paragraphs_created_at
            ON paragraphs (created_at DESC);
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS paragraphs;")
