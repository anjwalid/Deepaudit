"""Remplace le chinois par le français dans les modèles de prompts et les règles système

La colonne content_zh devient content_fr. Les modèles et ensembles de règles
système (en chinois) sont supprimés : init_templates les recrée en français au
démarrage. Les éléments créés par les utilisateurs sont conservés.
"""

from alembic import op

revision = "013_french_prompt_templates"
down_revision = "012_add_user_token_version"
branch_labels = None
depends_on = None


def _delete_system_rows() -> None:
    op.execute("DELETE FROM prompt_templates WHERE is_system")
    op.execute(
        "DELETE FROM audit_rules WHERE rule_set_id IN "
        "(SELECT id FROM audit_rule_sets WHERE is_system)"
    )
    op.execute("DELETE FROM audit_rule_sets WHERE is_system")


def upgrade() -> None:
    op.alter_column("prompt_templates", "content_zh", new_column_name="content_fr")
    _delete_system_rows()


def downgrade() -> None:
    _delete_system_rows()
    op.alter_column("prompt_templates", "content_fr", new_column_name="content_zh")
