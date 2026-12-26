"""Bilan des langages d'un projet et choix manuel."""

import sqlalchemy as sa
from alembic import op

revision = "016_project_language_report"
down_revision = "015_branding_admin_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("language_report", sa.Text(), nullable=True))
    op.add_column(
        "projects",
        sa.Column("languages_manual", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("projects", "languages_manual")
    op.drop_column("projects", "language_report")
