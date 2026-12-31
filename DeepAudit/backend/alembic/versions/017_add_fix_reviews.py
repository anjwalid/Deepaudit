"""Suivi des corrections entre deux versions d'un projet."""

import sqlalchemy as sa
from alembic import op

revision = "017_fix_reviews"
down_revision = "016_project_language_report"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "code_manifests",
        sa.Column("owner_id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_fingerprint", sa.String(64), nullable=True),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_code_manifests_project_id", "code_manifests", ["project_id"])

    op.create_table(
        "fix_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("base_task_id", sa.String(36), sa.ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("base_review_id", sa.String(36), sa.ForeignKey("fix_reviews.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("branch_name", sa.String(255), nullable=True),
        sa.Column("source_label", sa.String(500), nullable=True),
        sa.Column("source_fingerprint", sa.String(64), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="preparing"),
        sa.Column("mode", sa.String(10), nullable=False, server_default="both"),
        sa.Column("sandbox_scope", sa.String(10), nullable=False, server_default="high"),
        sa.Column("token_budget", sa.Integer(), nullable=True),
        sa.Column("tokens_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("warnings", sa.JSON(), nullable=True),
        sa.Column("changes", sa.JSON(), nullable=True),
        sa.Column("known_findings", sa.JSON(), nullable=True),
        sa.Column("audit_task_id", sa.String(36), sa.ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("owner", sa.JSON(), nullable=True),
        sa.Column("run_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_fix_reviews_project_id", "fix_reviews", ["project_id"])
    op.create_index("ix_fix_reviews_status", "fix_reviews", ["status"])

    op.create_table(
        "fix_review_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("review_id", sa.String(36), sa.ForeignKey("fix_reviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(36), sa.ForeignKey("agent_findings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("previous_verdict", sa.String(20), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("verdict", sa.String(20), nullable=True),
        sa.Column("method", sa.String(10), nullable=True),
        sa.Column("reasoning", sa.Text(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column("remaining", sa.JSON(), nullable=True),
        sa.Column("notes", sa.JSON(), nullable=True),
        sa.Column("test_output", sa.Text(), nullable=True),
        sa.Column("regression", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("tokens_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manual_verdict", sa.String(20), nullable=True),
        sa.Column("manual_comment", sa.Text(), nullable=True),
        sa.Column("manual_by", sa.String(255), nullable=True),
        sa.Column("manual_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_fix_review_items_review_id", "fix_review_items", ["review_id"])


def downgrade() -> None:
    op.drop_table("fix_review_items")
    op.drop_table("fix_reviews")
    op.drop_table("code_manifests")
