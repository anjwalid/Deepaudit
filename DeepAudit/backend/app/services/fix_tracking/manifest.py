"""Empreintes d'une version du code : ce qu'il faut garder pour comparer sans garder le code."""

import json
import logging
import os
import re
import tomllib
import zlib
from collections.abc import Callable, Iterator
from hashlib import sha256
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fix_review import CodeManifest
from app.services.audit_engine.intelligence import CodeIndex
from app.services.audit_engine.intelligence._detection import is_entrypoint
from app.services.audit_engine.intelligence.indexer import MAX_FILE_BYTES, excluded_path
from app.services.audit_engine.intelligence.languages import LANGUAGE_BY_SUFFIX, SourceExtractor

logger = logging.getLogger(__name__)

VERSION = 1
_ROUTE = re.compile(
    r"(?<![A-Za-z])(get|post|put|patch|delete|route|api_route|websocket|request)(?:Mapping)?\s*\(\s*"
    r"(?:(?:path|value)\s*=\s*)?[\[{]?\s*[\"'`]([^\"'`]*)[\"'`]",
    re.I,
)
_REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?\s*([^#;]*)")
_GO_MODULE = re.compile(r"^\s*(?:require\s+)?([\w.-]+\.[\w./-]+)\s+(v[\w.+-]+)", re.M)
_MAVEN = re.compile(r"<dependency>(.*?)</dependency>", re.S)


def _short(data: bytes) -> str:
    return sha256(data).hexdigest()[:32]


def _soft(data: bytes) -> bytes:
    """Sans les lignes vides ni les espaces de fin de ligne. L'indentation reste : elle compte en Python."""
    lines = (line.rstrip() for line in data.replace(b"\r\n", b"\n").split(b"\n"))
    return b"\n".join(line for line in lines if line)


def _walk(root: Path, directory: str = "") -> Iterator[str]:
    try:
        entries = sorted(os.scandir(root / directory), key=lambda entry: entry.name)
    except OSError:
        return
    for entry in entries:
        path = f"{directory}/{entry.name}" if directory else entry.name
        if entry.name in {"__MACOSX", ".DS_Store"} or excluded_path(path, ()):
            continue
        if entry.is_dir(follow_symlinks=False):
            yield from _walk(root, path)
        elif entry.is_file(follow_symlinks=False):
            yield path


def _route(symbol: Any) -> str:
    """« POST /virement » quand le code le dit, sinon le nom de la fonction."""
    for text in (*symbol.decorators, symbol.signature or ""):
        if found := _ROUTE.search(text):
            verb = found[1].upper()
            verb = "" if verb in {"ROUTE", "API_ROUTE", "REQUEST"} else verb
            return f"{verb} {found[2] or '/'}".strip()
    return symbol.qualified_name


def _outline(symbols: list[Any], entries: set[str], data: bytes) -> tuple[dict[str, str], list[list]]:
    lines = data.replace(b"\r\n", b"\n").split(b"\n")
    hashes, routes = {}, []
    for symbol in symbols:
        if symbol.kind in {"function", "method", "route", "query"}:
            body = _soft(b"\n".join(lines[symbol.line_start - 1 : symbol.line_end]))
            # Une route compte avec ses décorateurs : retirer @login_required est un changement.
            hashes[symbol.qualified_name] = _short(body + "\n".join(symbol.decorators).encode())[:12]
        if symbol.symbol_id in entries and symbol.kind not in {"class", "struct", "module"}:
            routes.append([_route(symbol), symbol.name, symbol.line_start])
    return hashes, routes


def _dependencies(path: str, data: bytes) -> dict[str, str]:
    """Versions déclarées. Un fichier mal formé est ignoré : il ne doit jamais bloquer un audit."""
    name = path.rsplit("/", 1)[-1].lower()
    text = data.decode("utf-8", "replace")
    try:
        if name.startswith("requirements") and name.endswith(".txt"):
            found = (_REQUIREMENT.match(line) for line in text.splitlines() if not line.lstrip().startswith(("#", "-")))
            return {match[1].lower(): match[2].strip() or "*" for match in found if match}
        if name in {"package.json", "composer.json"}:
            content = json.loads(text)
            groups = ("dependencies", "devDependencies", "require", "require-dev")
            return {str(k): str(v) for group in groups for k, v in (content.get(group) or {}).items()}
        if name == "pyproject.toml":
            content = tomllib.loads(text)
            listed = content.get("project", {}).get("dependencies", [])
            found = (_REQUIREMENT.match(line) for line in listed if isinstance(line, str))
            poetry = content.get("tool", {}).get("poetry", {}).get("dependencies", {})
            return {match[1].lower(): match[2].strip() or "*" for match in found if match} | {
                k: v if isinstance(v, str) else json.dumps(v) for k, v in poetry.items()
            }
        if name == "go.mod":
            return dict(_GO_MODULE.findall(text))
        if name == "pom.xml":
            result = {}
            for block in _MAVEN.findall(text):
                tags = dict(re.findall(r"<(groupId|artifactId|version)>\s*([^<]*?)\s*</", block))
                if tags.get("artifactId"):
                    result[f"{tags.get('groupId', '')}:{tags['artifactId']}"] = tags.get("version", "*")
            return result
    except (ValueError, AttributeError, TypeError):
        logger.debug("Fichier de dépendances illisible : %s", path)
    return {}


def _index_symbols(index: CodeIndex) -> dict[str, tuple[list[Any], set[str]]]:
    from app.services.audit_engine.intelligence.indexer import _symbol

    result: dict[str, tuple[list[Any], set[str]]] = {}
    for row in index._db.execute("SELECT * FROM symbols ORDER BY file_path, line_start"):
        symbols, entries = result.setdefault(row["file_path"], ([], set()))
        symbols.append(_symbol(row))
        if row["is_entrypoint"]:
            entries.add(row["symbol_id"])
    return result


def build_manifest(
    root: str | Path,
    *,
    index: CodeIndex | None = None,
    previous: dict | None = None,
    outline: bool = True,
    cancel_check: Callable[[], bool] = lambda: False,
) -> dict:
    """Une version du code en empreintes.

    `index` évite de relire la structure pendant un audit ; `previous` évite de relire les fichiers
    qui n'ont pas changé ; `outline=False` ne garde que les fichiers, pour aller vite.
    """
    root = Path(root).resolve()
    known = _index_symbols(index) if index is not None else None
    before = {entry[0]: path for path, entry in (previous or {}).get("files", {}).items()}
    extractor = SourceExtractor() if outline and known is None else None
    files: dict[str, list] = {}
    symbols: dict[str, dict[str, str]] = {}
    routes: dict[str, list] = {}
    dependencies: dict[str, dict[str, str]] = {}
    for path in _walk(root):
        if cancel_check():
            raise InterruptedError
        try:
            absolute = root / path
            size = absolute.stat().st_size
            if size > MAX_FILE_BYTES:
                digest = sha256()
                with absolute.open("rb") as stream:
                    while chunk := stream.read(1024 * 1024):
                        digest.update(chunk)
                exact = digest.hexdigest()[:32]
                files[path] = [exact, exact, size]
                continue
            data = absolute.read_bytes()
        except OSError:
            continue
        exact = _short(data)
        files[path] = [exact, _short(_soft(data)), size]
        if found := _dependencies(path, data):
            dependencies[path] = found
        if not outline:
            continue
        source = before.get(exact)
        if source is not None and (previous or {}).get("outline"):
            if source in previous["symbols"]:
                symbols[path] = previous["symbols"][source]
            if source in previous["routes"]:
                routes[path] = previous["routes"][source]
            continue
        try:
            if known is not None:
                listed, entries = known.get(path, ([], set()))
            else:
                language = LANGUAGE_BY_SUFFIX.get(absolute.suffix.lower())
                if not language or b"\0" in data:
                    continue
                parsed = extractor.extract(path, data, language)
                listed = parsed.symbols
                entries = {s.symbol_id for s in listed if is_entrypoint(s, s.symbol_id in parsed.default_exports)}
            hashes, entrypoints = _outline(listed, entries, data)
        except Exception as exc:  # un fichier impossible à analyser reste comparé en entier
            logger.debug("Structure illisible pour %s : %s", path, exc)
            continue
        if hashes:
            symbols[path] = hashes
        if entrypoints:
            routes[path] = entrypoints
    return {
        "version": VERSION, "outline": outline, "files": files,
        "symbols": symbols, "routes": routes, "dependencies": dependencies,
    }


async def save_manifest(
    db: AsyncSession, owner_id: str, project_id: str, manifest: dict, fingerprint: str | None
) -> None:
    data = zlib.compress(json.dumps(manifest, separators=(",", ":")).encode(), 6)
    row = await db.get(CodeManifest, owner_id)
    if row is None:
        db.add(CodeManifest(owner_id=owner_id, project_id=project_id, data=data, source_fingerprint=fingerprint))
    else:
        row.data, row.source_fingerprint = data, fingerprint


async def load_manifest(db: AsyncSession, owner_id: str | None) -> dict | None:
    row = await db.get(CodeManifest, owner_id) if owner_id else None
    if row is None:
        return None
    manifest = json.loads(zlib.decompress(row.data))
    return manifest if manifest.get("version") == VERSION else None
