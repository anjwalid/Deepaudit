from pathlib import Path


def resolve_project_path(project_root: str, path: str) -> str:
    """Resolve a host path and require its real destination to be inside the project."""
    root = Path(project_root).resolve()
    try:
        target = (root / path).resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError("Impossible de résoudre le chemin du fichier du projet") from exc
    if not target.is_relative_to(root):
        raise ValueError("Erreur de sécurité : accès refusé aux chemins hors du dossier du projet")
    return str(target)
