"""Planning des audits."""

import sqlalchemy as sa
from alembic import op

revision = "018_planning"
down_revision = "017_fix_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_schedules",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("kind", sa.String(20), nullable=False, server_default="audit"),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("start_date", sa.String(10), nullable=False),
        sa.Column("time", sa.String(5), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("repeat", sa.String(10), nullable=False, server_default="none"),
        sa.Column("weekdays", sa.JSON(), nullable=True),
        sa.Column("end_date", sa.String(10)),
        sa.Column("excluded", sa.JSON(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("stop_reason", sa.Text(), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_audit_schedules_project_id", "audit_schedules", ["project_id"])
    op.create_index("ix_audit_schedules_next_run_at", "audit_schedules", ["next_run_at"])
    op.create_table(
        "scheduled_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("schedule_id", sa.String(36), sa.ForeignKey("audit_schedules.id", ondelete="SET NULL"), nullable=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("repeated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("planned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="waiting"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("review_id", sa.String(36), sa.ForeignKey("fix_reviews.id", ondelete="SET NULL"), nullable=True),
        sa.Column("owner", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("schedule_id", "planned_at", name="uq_scheduled_run"),
    )
    op.create_index("ix_scheduled_runs_project_id", "scheduled_runs", ["project_id"])
    op.create_index("ix_scheduled_runs_planned_at", "scheduled_runs", ["planned_at"])
    op.create_index("ix_scheduled_runs_status", "scheduled_runs", ["status"])


def downgrade() -> None:
    op.drop_table("scheduled_runs")
    op.drop_table("audit_schedules")
