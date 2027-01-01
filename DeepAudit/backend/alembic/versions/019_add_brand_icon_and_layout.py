"""Icône de l'onglet, position, taille et fond du logo."""

import sqlalchemy as sa
from alembic import op

revision = "019_brand_layout"
down_revision = "018_planning"
branch_labels = None
depends_on = None

# Les valeurs de départ gardent l'affichage d'avant.
COLUMNS = (
    ("icon_png", sa.Text(), None),
    ("tab_name", sa.String(40), None),
    ("menu_align", sa.String(6), "left"),
    ("login_align", sa.String(6), "left"),
    ("report_align", sa.String(6), "right"),
    ("logo_size", sa.String(6), "medium"),
    ("logo_white_background", sa.Boolean(), sa.true()),
)


def upgrade() -> None:
    for name, kind, default in COLUMNS:
        op.add_column("branding", sa.Column(name, kind, nullable=default is None, server_default=default))


def downgrade() -> None:
    for name, _, _ in reversed(COLUMNS):
        op.drop_column("branding", name)
