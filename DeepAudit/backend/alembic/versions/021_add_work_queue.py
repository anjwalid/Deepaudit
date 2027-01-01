"""Charge : limites choisies par un administrateur, et une seule file pour tous les audits."""

import sqlalchemy as sa
from alembic import op

revision = "021_work_queue"
down_revision = "020_shared_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    moment = sa.DateTime(timezone=True)
    op.create_table(
        "load_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("parallel_audits", sa.Integer(), nullable=False),
        sa.Column("audits_per_person", sa.Integer(), nullable=True),
        sa.Column("agents_per_audit", sa.Integer(), nullable=False),
        sa.Column("scan_requests", sa.Integer(), nullable=False),
        sa.Column("scan_gap_ms", sa.Integer(), nullable=False),
        sa.Column("model_checked_at", moment, nullable=True),
        sa.Column("model_down_since", moment, nullable=True),
        sa.Column("model_problem", sa.Text(), nullable=True),
    )
    op.create_table(
        "queue_tickets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("work_id", sa.String(36), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("queued_at", moment, nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", moment, nullable=True),
        sa.Column("owner", sa.JSON(), nullable=True),
    )
    op.create_index("ix_queue_tickets_work_id", "queue_tickets", ["work_id"])
    # Les audits du planning qui attendaient déjà gardent leur place.
    op.execute(
        "INSERT INTO queue_tickets (id, kind, work_id, project_id, user_id, options, queued_at) "
        "SELECT id, 'planned', id, project_id, created_by, '{}', planned_at FROM scheduled_runs WHERE status = 'waiting'"
    )


def downgrade() -> None:
    op.drop_table("queue_tickets")
    op.drop_table("load_settings")
