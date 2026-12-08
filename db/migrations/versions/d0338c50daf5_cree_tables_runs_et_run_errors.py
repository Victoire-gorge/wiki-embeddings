"""cree tables runs et run_errors

Revision ID: d0338c50daf5
Revises: 1af5dcc930e2
Create Date: 2026-12-08 12:33:52.746366

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd0338c50daf5'
down_revision: Union[str, Sequence[str], None] = '1af5dcc930e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE runs (
            run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            watermark timestamptz,
            pages_scanned int NOT NULL DEFAULT 0,
            units_created int NOT NULL DEFAULT 0,
            units_embedded int NOT NULL DEFAULT 0,
            status text NOT NULL CHECK (status IN ('running', 'success', 'failed'))
        )
        """
    )
    op.execute(
        """
        CREATE TABLE run_errors (
            error_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            run_id bigint NOT NULL REFERENCES runs (run_id),
            page_id bigint REFERENCES pages (page_id),
            step text NOT NULL,
            message text NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    # étape 8 (fin de run) lit les erreurs d'un run donné
    op.execute("CREATE INDEX ix_run_errors_run_id ON run_errors (run_id)")


def downgrade() -> None:
    op.execute("DROP TABLE run_errors")
    op.execute("DROP TABLE runs")
