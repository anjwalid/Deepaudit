"""Fichiers utiles à un audit que la carte du code ne sait pas analyser : conteneurs, pipelines, scripts, SQL, infrastructure."""

import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from app.services.linguist import analyze_files, language_type

from ._detection import TEST_PATH
from .indexer import MAX_FILE_BYTES
from .languages import LANGUAGE_BY_SUFFIX

# Ordre de présentation à l'Architecte. Les autres langages suivent.
_FIRST = ("CI/CD", "Dockerfile", "Docker Compose", "Shell", "PowerShell", "HCL", "SQL", "PLpgSQL", "PLSQL", "TSQL")
_CI = re.compile(
    r"(?:^|/)(?:\.github/(?:workflows|actions)/.+\.ya?ml|\.gitlab-ci\.ya?ml|\.circleci/.+\.ya?ml"
    r"|azure-pipelines[^/]*\.ya?ml|bitbucket-pipelines\.ya?ml|\.travis\.ya?ml|Jenkinsfile[^/]*)$"
)
_COMPOSE = re.compile(r"(?:^|/)(?:docker-)?compose[^/]*\.ya?ml$")
MAX_FILES = 60
MAX_FILES_PER_LANGUAGE = 15


def _label(path: str, language: str) -> str | None:
    if _CI.search(path):
        return "CI/CD"
    if _COMPOSE.search(path):
        return "Docker Compose"
    return language if language_type(language) == "programming" or language == "SQL" else None


def unmapped_sources(root: Path, paths: Iterable[str]) -> dict[str, dict]:
    """{langage: {"total": n, "files": [...]}}, avec un nombre de chemins limité pour ne pas gonfler la demande."""

    def read(path: str) -> bytes:
        try:
            with open(root / path, "rb") as file:
                return file.read(MAX_FILE_BYTES)
        except OSError:
            return b""

    candidates = sorted(
        path
        for path in paths
        if PurePosixPath(path).suffix.lower() not in LANGUAGE_BY_SUFFIX and not TEST_PATH.search(path)
    )
    groups: dict[str, list[str]] = {}
    for path, language in sorted(analyze_files(candidates, read).files.items()):
        if label := _label(path, language):
            groups.setdefault(label, []).append(path)

    rank = {name: position for position, name in enumerate(_FIRST)}
    result, left = {}, MAX_FILES
    for name in sorted(groups, key=lambda name: (rank.get(name, len(rank)), -len(groups[name]), name)):
        # Les fichiers proches de la racine sont en général ceux qui servent vraiment.
        nearest = sorted(groups[name], key=lambda path: (path.count("/"), path))
        listed = nearest[: min(left, MAX_FILES_PER_LANGUAGE)]
        left -= len(listed)
        result[name] = {"total": len(groups[name]), "files": listed}
    return result
