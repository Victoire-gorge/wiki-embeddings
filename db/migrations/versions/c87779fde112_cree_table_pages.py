"""cree table pages

Revision ID: c87779fde112
Revises: 
Create Date: 2026-12-08 12:06:42.036249

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'c87779fde112'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # SQL brut (pas op.create_table) : choix du projet, pour garder la main
    # sur les colonnes générées, CHECK et index GIN qu'op.create_table ne
    # couvre pas bien (CLAUDE.md, « Modèle de données »).
    op.execute(
        """
        CREATE TABLE pages (
            page_id bigint PRIMARY KEY,
            title text NOT NULL,
            url text NOT NULL,
            lang text NOT NULL,
            namespace int NOT NULL,
            is_redirect boolean NOT NULL DEFAULT false,
            revision_id bigint NOT NULL,
            wikitext text NOT NULL,
            properties jsonb NOT NULL DEFAULT '{}'::jsonb,
            langlinks jsonb NOT NULL DEFAULT '{}'::jsonb,
            categories jsonb NOT NULL DEFAULT '[]'::jsonb,
            last_seen_at timestamptz NOT NULL DEFAULT now(),
            -- seule propriété SMW promue aujourd'hui (règle de promotion :
            -- promue si et seulement si elle sert de filtre dans le payload
            -- Qdrant, voir PAYLOAD_FIELDS dans qdrant_collection.py)
            page_type text GENERATED ALWAYS AS (properties ->> 'page_type') STORED
        )
        """
    )
    op.execute("CREATE INDEX ix_pages_page_type ON pages (page_type)")
    # `production` est multivaluée (pas de colonne générée, CLAUDE.md) : un
    # GIN sur la totalité de `properties` couvre le containment sur
    # n'importe quelle clé, dont `production`, sans index dédié à refaire
    # si une autre propriété multivaluée est promue plus tard.
    op.execute("CREATE INDEX ix_pages_properties ON pages USING GIN (properties)")


def downgrade() -> None:
    op.execute("DROP TABLE pages")
