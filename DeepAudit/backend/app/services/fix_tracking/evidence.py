"""Contrôles sans IA : le code cité existe-t-il vraiment, l'ancien code est-il encore là ?"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from app.services.audit_engine.intelligence import CodeIndex
from app.services.audit_engine.intelligence.search import workspace_path

_NUMBER = re.compile(r"^\s*\d+\s*[|:]\s?")
_NEAR = 60
_MIN_CHARS = 6


@dataclass(frozen=True)
class Place:
    file_path: str
    line_start: int
    line_end: int
    code: str


def _flat(line: str) -> str:
    return re.sub(r"\s+", "", line)


def snippet_lines(snippet: str | None) -> list[str]:
    """Les lignes utiles d'un extrait, sans les numéros que l'outil de lecture ajoute."""
    lines = (snippet or "").replace("\r\n", "\n").split("\n")
    filled = [line for line in lines if line.strip()]
    if filled and all(_NUMBER.match(line) for line in filled):
        filled = [_NUMBER.sub("", line) for line in filled]
    flat = [_flat(line) for line in filled]
    return [line for line in flat if line not in {"...", "…"}]


def _source(index: CodeIndex, path: str) -> list[str] | None:
    try:
        data = index._content(index.repo_root / workspace_path(path))
    except ValueError:
        return None
    return None if data is None else data.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")


def find_in_lines(lines: list[str], wanted: list[str], near: int | None = None) -> tuple[int, int] | None:
    """Position (à partir de 1) des lignes demandées, à la suite, en ignorant espaces et lignes vides."""
    if sum(map(len, wanted)) < _MIN_CHARS:
        return None
    filled = [(number, flat) for number, line in enumerate(lines, 1) if (flat := _flat(line))]
    found = []
    for start in range(len(filled) - len(wanted) + 1):
        window = filled[start : start + len(wanted)]
        middle = [flat for _, flat in window]
        if middle[1:-1] != wanted[1:-1]:
            continue
        # Une citation peut commencer ou finir au milieu d'une ligne.
        if len(wanted) == 1:
            match = wanted[0] in middle[0]
        else:
            match = middle[0].endswith(wanted[0]) and middle[-1].startswith(wanted[-1])
        if match:
            found.append((window[0][0], window[-1][0]))
    if not found:
        return None
    return min(found, key=lambda place: abs(place[0] - near)) if near else found[0]


def check_quote(index: CodeIndex, file_path: str, line: int | None, code: str) -> Place | None:
    """Le code cité, à sa vraie ligne. None s'il n'existe pas dans ce fichier."""
    lines = _source(index, file_path)
    wanted = snippet_lines(code)
    if lines is None or not wanted:
        return None
    place = find_in_lines(lines, wanted, line)
    if place is None:
        return None
    return Place(workspace_path(file_path), *place, "\n".join(lines[place[0] - 1 : place[1]]))


def find_copies(index: CodeIndex, snippet: str | None, *, limit: int = 5, first: Iterable[str] = ()) -> list[Place]:
    """Où l'ancien code fautif existe encore, même dans un autre fichier."""
    wanted = snippet_lines(snippet)
    if sum(map(len, wanted)) < 15:
        return []
    longest = max(wanted, key=len)
    # Un morceau sans espace, cherché tel quel, écarte presque tous les fichiers sans les découper.
    original = max((snippet or "").split(), key=len).encode()
    first = [path for path in first if path]
    paths = [*first, *sorted(index.file_paths() - set(first))]
    places = []
    for path in paths:
        try:
            data = (index.repo_root / path).read_bytes()
        except OSError:
            continue
        if original not in data:
            continue
        lines = data.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
        if not any(longest in _flat(line) for line in lines):
            continue
        if place := find_in_lines(lines, wanted):
            places.append(Place(path, *place, "\n".join(lines[place[0] - 1 : place[1]])))
            if len(places) >= limit:
                break
    return places


def find_function(index: CodeIndex, name: str | None, path: str | None, *, limit: int = 5) -> list[dict]:
    """Où la fonction de l'ancienne faille se trouve aujourd'hui, son ancien fichier d'abord."""
    short = re.split(r"[.:#]", (name or "").strip())[-1]
    if not re.fullmatch(r"\w{2,}", short):
        return []
    rows = index._db.execute(
        "SELECT file_path, qualified_name, line_start, line_end FROM symbols WHERE name=? AND kind<>'module' "
        "ORDER BY file_path<>?, file_path, line_start LIMIT ?",
        (short, path or "", limit),
    )
    return [dict(row) for row in rows]


def file_exists(root: Path, path: str | None) -> bool:
    try:
        return bool(path) and (root / workspace_path(path)).is_file()
    except ValueError:
        return False
