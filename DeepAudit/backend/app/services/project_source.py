"""À quel dépôt un travail est lié."""

from app.models.project import Project


def project_source_target(project: Project) -> dict[str, str | None]:
    """Le dépôt visé par un audit : en changer l'adresse ne doit pas détourner un audit en attente ou repris."""
    return {
        "source_type": project.source_type,
        "repository_type": project.repository_type,
        "repository_url": (project.repository_url or "").strip() or None,
    }
