"""cree table units

Revision ID: 1af5dcc930e2
Revises: c87779fde112
Create Date: 2026-12-08 12:17:29.505894

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '1af5dcc930e2'
down_revision: Union[str, Sequence[str], None] = 'c87779fde112'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE units (
            unit_id uuid PRIMARY KEY,
            page_id bigint NOT NULL REFERENCES pages (page_id) ON DELETE CASCADE,
            unit_type text NOT NULL,
            unit_index int NOT NULL,
            heading text,
            text text NOT NULL,
            content_hash text NOT NULL,
            token_count int NOT NULL,
            embedded_at timestamptz,
            model_name text
        )
        """
    )
    # étape 4 (diff) compare les unités d'une page à la fois
    op.execute("CREATE INDEX ix_units_page_id ON units (page_id)")
    # étape 5 (reprise) : retraiter tout ce qui a embedded_at IS NULL
    op.execute(
        "CREATE INDEX ix_units_embedded_at_null "
        "ON units (page_id) WHERE embedded_at IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP TABLE units")
