"""Expand discovery to the ten companies in the October 2026 Nifty IT factsheet.

Reference: https://www.niftyindices.com/Factsheet/ind_nifty_it.pdf
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0003_expand_catalog"
down_revision = "0002_live_intake"
branch_labels = None
depends_on = None


NEW_COMPANIES = [
    ("issuer_tcs", "Tata Consultancy Services Limited", "TCS", ["Tata Consultancy", "Tata Consulting"]),
    ("issuer_hcltech", "HCL Technologies Limited", "HCLTECH", ["HCLTech", "HCL"]),
    ("issuer_techm", "Tech Mahindra Limited", "TECHM", ["Mahindra Tech"]),
    ("issuer_coforge", "Coforge Limited", "COFORGE", ["NIIT Technologies"]),
    ("issuer_persistent", "Persistent Systems Limited", "PERSISTENT", []),
    ("issuer_ltm", "LTM Limited", "LTM", ["LTIM", "LTIMindtree", "LTI Mindtree", "Mindtree", "L&T Infotech"]),
    ("issuer_mphasis", "Mphasis Limited", "MPHASIS", []),
    ("issuer_ofss", "Oracle Financial Services Software Limited", "OFSS", ["Oracle Financial Services"]),
]


def upgrade():
    op.alter_column("issuers", "cik", existing_type=sa.String(10), nullable=True)
    op.add_column("issuers", sa.Column(
        "aliases", ARRAY(sa.String(120)), server_default="{}", nullable=False,
    ))
    issuers = sa.table(
        "issuers",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
        sa.column("symbol", sa.String),
        sa.column("nse_symbol", sa.String),
        sa.column("cik", sa.String),
        sa.column("aliases", ARRAY(sa.String(120))),
    )
    op.bulk_insert(issuers, [
        {"id": identifier, "name": name, "symbol": symbol, "nse_symbol": symbol, "cik": None, "aliases": aliases}
        for identifier, name, symbol, aliases in NEW_COMPANIES
    ])
    op.execute(issuers.update().where(issuers.c.id == "issuer_infosys").values(aliases=["Infosys Technologies"]))


def downgrade():
    issuers = sa.table("issuers", sa.column("id", sa.String))
    op.execute(issuers.delete().where(issuers.c.id.in_([row[0] for row in NEW_COMPANIES])))
    op.drop_column("issuers", "aliases")
    op.alter_column("issuers", "cik", existing_type=sa.String(10), nullable=False)
