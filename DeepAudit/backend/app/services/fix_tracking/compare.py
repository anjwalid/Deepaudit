"""Trier ce qui a changé entre deux versions, sans IA."""

from collections import defaultdict
from pathlib import PurePosixPath
from typing import Any

from app.services.audit_engine.intelligence.languages import LANGUAGE_BY_SUFFIX

_SETTINGS = (".env", ".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml", ".properties", ".json", ".tf")


def _is_setting(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return name.startswith((".env", "dockerfile", "docker-compose", "nginx")) or name.endswith(_SETTINGS)


def compare(base: dict | None, new: dict) -> dict[str, Any]:
    """Le tri montré avant de lancer l'IA. `base` vaut None quand la version de départ est inconnue."""
    if base is None:
        return {"known": False, "files_total": len(new["files"])}
    old, now = base["files"], new["files"]
    added, deleted = now.keys() - old.keys(), old.keys() - now.keys()
    # Même contenu ailleurs : un déplacement, pas une nouveauté.
    by_content: dict[str, list[str]] = defaultdict(list)
    for path in sorted(deleted):
        by_content[old[path][1]].append(path)
    moved = []
    for path in sorted(added):
        if now[path][2] and by_content.get(now[path][1]):
            moved.append([by_content[now[path][1]].pop(0), path])
    added -= {new_path for _, new_path in moved}
    deleted -= {old_path for old_path, _ in moved}
    common = old.keys() & now.keys()
    different = {path for path in common if old[path][0] != now[path][0]}
    cosmetic = {path for path in different if old[path][1] == now[path][1]}
    modified = different - cosmetic

    outline = bool(base.get("outline") and new.get("outline"))
    functions = {}
    routes_added, routes_removed = [], []
    if outline:
        for path in sorted(modified):
            before, after = base["symbols"].get(path, {}), new["symbols"].get(path, {})
            changes = {
                "added": sorted(after.keys() - before.keys()),
                "changed": sorted(name for name in after.keys() & before.keys() if after[name] != before[name]),
                "removed": sorted(before.keys() - after.keys()),
            }
            if any(changes.values()):
                functions[path] = changes
        renamed = dict(moved)
        previous = {
            (renamed.get(path, path), label) for path, items in base["routes"].items() for label, _, _ in items
        }
        current = {(path, label) for path, items in new["routes"].items() for label, _, _ in items}
        labels_before = {label for _, label in previous}
        labels_now = {label for _, label in current}
        for path in sorted(new["routes"]):
            for label, name, line in new["routes"][path]:
                # Une API déplacée dans un autre fichier n'est pas nouvelle.
                if (path, label) not in previous and label not in labels_before:
                    routes_added.append({"label": label, "file": path, "name": name, "line": line})
        routes_removed = [
            {"label": label, "file": path}
            for path, label in sorted(previous - current)
            if label not in labels_now
        ]
    else:
        # Sans la structure de l'ancienne version, seules les API des nouveaux fichiers sont sûres.
        for path in sorted(added & new["routes"].keys()):
            routes_added += [
                {"label": label, "file": path, "name": name, "line": line} for label, name, line in new["routes"][path]
            ]

    dependencies = []
    for path in sorted(new["dependencies"].keys() | base["dependencies"].keys()):
        if path in deleted:
            continue
        before, after = base["dependencies"].get(path, {}), new["dependencies"].get(path, {})
        for name in sorted(before.keys() | after.keys()):
            if before.get(name) != after.get(name):
                dependencies.append({"file": path, "name": name, "before": before.get(name), "after": after.get(name)})

    smallest = min(len(old), len(now))
    kept = len(common) + len(moved)
    touched = len(modified) + len(added)
    return {
        "known": True,
        "outline": outline,
        "files_total": len(now),
        "files_before": len(old),
        "added": sorted(added),
        "modified": sorted(modified),
        "deleted": sorted(deleted),
        "moved": moved,
        "cosmetic": len(cosmetic),
        "unchanged": len(common) - len(different),
        "functions": functions,
        "routes_added": routes_added,
        "routes_removed": routes_removed,
        "settings": sorted(path for path in modified | added if _is_setting(path)),
        "dependencies": dependencies,
        "same_code": not (added or modified or deleted or moved),
        "other_project": bool(smallest >= 5 and kept < smallest * 0.1),
        "mostly_new": bool(len(now) >= 10 and touched > len(now) * 0.6),
    }


def focus_files(changes: dict, *, limit: int | None = None) -> list[str]:
    """Les fichiers changés que les agents savent lire, les plus utiles d'abord."""
    routes = {item["file"] for item in changes.get("routes_added", ())}
    paths = [*changes.get("added", ()), *changes.get("modified", ())]
    readable = [
        path for path in paths
        if PurePosixPath(path).suffix.lower() in LANGUAGE_BY_SUFFIX or _is_setting(path) or "." not in PurePosixPath(path).name
    ]
    readable.sort(key=lambda path: (path not in routes, PurePosixPath(path).suffix.lower() not in LANGUAGE_BY_SUFFIX, path))
    return readable[:limit]
