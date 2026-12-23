"""Scope investigations to an account and persist recovery attempts and feedback."""

from alembic import op
import sqlalchemy as sa

revision = "0006_private_reports"
down_revision = "0005_agent_rag"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("analysis_runs", sa.Column("owner_id", sa.String(128)))
    op.add_column("analysis_runs", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("analysis_runs", sa.Column("started_at", sa.DateTime(timezone=True)))
    op.add_column("analysis_runs", sa.Column("finished_at", sa.DateTime(timezone=True)))
    op.drop_constraint("analysis_runs_idempotency_key_key", "analysis_runs", type_="unique")
    op.create_unique_constraint("uq_analysis_runs_owner_key", "analysis_runs", ["owner_id", "idempotency_key"])
    op.create_index("ix_analysis_runs_owner_id", "analysis_runs", ["owner_id"])
    op.create_table(
        "report_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("analysis_runs.id"), nullable=False),
        sa.Column("owner_id", sa.String(128), nullable=False),
        sa.Column("finding_index", sa.Integer()),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_report_feedback_run_id", "report_feedback", ["run_id"])


def downgrade():
    op.drop_table("report_feedback")
    op.drop_index("ix_analysis_runs_owner_id", table_name="analysis_runs")
    op.drop_constraint("uq_analysis_runs_owner_key", "analysis_runs", type_="unique")
    # Owner-scoped keys may repeat across users. Preserve the run, clear only
    # keys whose old global uniqueness cannot be restored.
    op.execute("""UPDATE analysis_runs SET idempotency_key = NULL WHERE idempotency_key IN (
        SELECT idempotency_key FROM analysis_runs GROUP BY idempotency_key HAVING count(*) > 1
    )""")
    op.create_unique_constraint("analysis_runs_idempotency_key_key", "analysis_runs", ["idempotency_key"])
    for column in ("finished_at", "started_at", "attempts", "owner_id"):
        op.drop_column("analysis_runs", column)
