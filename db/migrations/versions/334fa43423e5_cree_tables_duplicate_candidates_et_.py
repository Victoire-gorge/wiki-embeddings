"""cree tables duplicate_candidates et candidate_evidence

Revision ID: 334fa43423e5
Revises: d0338c50daf5
Create Date: 2026-12-10 20:33:16.777331

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '334fa43423e5'
down_revision: Union[str, Sequence[str], None] = 'd0338c50daf5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE duplicate_candidates (
            candidate_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            page_a bigint NOT NULL REFERENCES pages (page_id),
            page_b bigint NOT NULL REFERENCES pages (page_id),
            score real NOT NULL,
            status text NOT NULL DEFAULT 'new'
                CHECK (status IN ('new', 'confirmed', 'rejected', 'merged')),
            model_name text NOT NULL,
            run_id bigint NOT NULL REFERENCES runs (run_id),
            first_seen_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CHECK (page_a < page_b),
            UNIQUE (page_a, page_b)
        )
        """
    )
    # une interface de revue filtre d'abord sur les candidats 'new'
    op.execute(
        "CREATE INDEX ix_duplicate_candidates_status ON duplicate_candidates (status)"
    )

    op.execute(
        """
        CREATE TABLE candidate_evidence (
            candidate_id bigint NOT NULL REFERENCES duplicate_candidates (candidate_id),
            unit_a uuid NOT NULL REFERENCES units (unit_id) ON DELETE CASCADE,
            unit_b uuid NOT NULL REFERENCES units (unit_id) ON DELETE CASCADE,
            score real NOT NULL,
            CHECK (unit_a < unit_b),
            PRIMARY KEY (candidate_id, unit_a, unit_b)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE candidate_evidence")
    op.execute("DROP TABLE duplicate_candidates")
