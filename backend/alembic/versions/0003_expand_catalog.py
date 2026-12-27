"""Add nullable identifiers and issuer aliases to the catalog."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0003_expand_catalog"
down_revision = "0002_live_intake"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("issuers", "cik", existing_type=sa.String(10), nullable=True)
    op.add_column("issuers", sa.Column(
        "aliases", ARRAY(sa.String(120)), server_default="{}", nullable=False,
    ))

def downgrade():
    op.drop_column("issuers", "aliases")
    op.alter_column("issuers", "cik", existing_type=sa.String(10), nullable=False)
