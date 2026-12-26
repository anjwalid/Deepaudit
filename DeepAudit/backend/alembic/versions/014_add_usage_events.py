"""Journal de consommation pour les quotas mensuels."""

import sqlalchemy as sa
from alembic import op

revision = "014_add_usage_events"
down_revision = "013_french_prompt_templates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "usage_events",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_usage_events_user_kind_created", "usage_events", ["user_id", "kind", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_usage_events_user_kind_created", table_name="usage_events")
    op.drop_table("usage_events")
