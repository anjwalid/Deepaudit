"""Un modèle d'IA commun, et le nom du modèle utilisé sur chaque audit."""

import json

import sqlalchemy as sa
from alembic import op

revision = "020_shared_model"
down_revision = "019_brand_layout"
branch_labels = None
depends_on = None

AUDITS = ("agent_tasks", "audit_tasks", "fix_reviews")


def upgrade() -> None:
    op.create_table(
        "shared_model",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("config", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.String(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    for table in AUDITS:
        op.add_column(table, sa.Column("model_name", sa.String(255), nullable=True))
    _adopt_administrator_model(op.get_bind())


def _adopt_administrator_model(connection) -> None:
    """Reprendre le modèle des administrateurs s'ils ont tous le même. Sinon, un administrateur choisit à l'écran."""
    rows = connection.execute(sa.text(
        "SELECT c.llm_config, u.full_name, u.email FROM user_configs c JOIN users u ON u.id = c.user_id "
        "WHERE u.is_active AND (u.role = 'admin' OR u.is_superuser) "
        "ORDER BY COALESCE(c.updated_at, c.created_at) DESC"
    )).all()
    saved = []
    for raw, name, email in rows:
        try:
            config = json.loads(raw or "{}")
        except ValueError:
            continue
        if isinstance(config, dict) and config.get("llmProvider"):
            saved.append((config, name or email))
    targets = {tuple(str(config.get(key) or "") for key in ("llmProvider", "llmModel", "llmBaseUrl")) for config, _ in saved}
    if len(targets) == 1:
        # Copié tel quel : la clé reste chiffrée avec la clé du serveur.
        config, author = saved[0]
        connection.execute(
            sa.text("INSERT INTO shared_model (id, config, updated_by) VALUES (1, :config, :author)"),
            {"config": json.dumps(config), "author": author},
        )


def downgrade() -> None:
    for table in AUDITS:
        op.drop_column(table, "model_name")
    op.drop_table("shared_model")
