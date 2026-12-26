"""Langage de chaque fichier d'un projet, avec les règles de GitHub Linguist.

Le nom du fichier suffit presque toujours. Le contenu n'est lu que si plusieurs langages restent possibles.
"""

import json
import os
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import cache, lru_cache
from pathlib import Path
from posixpath import basename

import regex

from app.services.archive import validate_zip

_DATA_FILE = Path(__file__).with_name("linguist.json")
_READ_BYTES = 50 * 1024
_TAIL_BYTES = 4 * 1024
# Un fichier piégé ne doit pas bloquer le serveur : chaque règle a un temps limité.
_RULE_TIMEOUT = 0.2

Read = Callable[[str], bytes]


@cache
def _data() -> dict:
    return json.loads(_DATA_FILE.read_text(encoding="utf-8"))


def language_type(name: str) -> str:
    """programming, markup, data ou prose."""
    return _data()["types"].get(name, "data")


@lru_cache(maxsize=2048)
def _compiled(pattern: str) -> regex.Pattern:
    # En Ruby, ^ et $ valent toujours pour chaque ligne, \h est un chiffre hexadécimal et (?m) fait lire « . » sur plusieurs lignes.
    pattern = pattern.replace(r"\h", "[0-9a-fA-F]").replace("(?m)", "(?s)").replace(r"\z", r"\Z")
    return regex.compile(pattern, regex.MULTILINE | regex.VERSION1)


def _found(pattern: str | list[str], text: str) -> bool:
    patterns = [pattern] if isinstance(pattern, str) else pattern
    return any(_compiled(item).search(text, timeout=_RULE_TIMEOUT) for item in patterns)


def _matches(rule: dict, text: str) -> bool:
    if "and" in rule:
        return all(_matches(part, text) for part in rule["and"])
    if "pattern" in rule:
        return _found(rule["pattern"], text)
    if "negative_pattern" in rule:
        return not _found(rule["negative_pattern"], text)
    if "named_pattern" in rule:
        return _found(_data()["named_patterns"][rule["named_pattern"]], text)
    return True


def _by_rules(name: str, text: str) -> list[str]:
    for group in _data()["heuristics"]:
        if name.endswith(tuple(group["extensions"])):
            try:
                for rule in group["rules"]:
                    if _matches(rule, text):
                        found = rule["language"]
                        return [found] if isinstance(found, str) else list(found)
            except TimeoutError:
                pass
            return []
    return []


def _by_extension(name: str) -> list[str]:
    """La plus longue extension connue l'emporte : « .html.erb » avant « .erb »."""
    parts = name.split(".")
    for start in range(1, len(parts)):
        if found := _data()["extensions"].get("." + ".".join(parts[start:])):
            return found
    return []


_ENV_OPTIONS = regex.compile(r"(?:(?:-[i0uCSv]*|--\S+)\s+)+|(?:\S+=\S+\s+)+")
_EXEC = regex.compile(r"exec (\w+)[\s\"']+\$0[\s\"']+\$@")


def _interpreter(text: str) -> str | None:
    if not text.startswith("#!"):
        return None
    lines = text.split("\n", 5)[:5]
    first = lines[0][2:].strip()
    path, _, rest = first.partition(" ")
    script = path.rpartition("/")[2]
    if script == "env":
        rest = rest.strip()
        while option := _ENV_OPTIONS.match(rest):
            rest = rest[option.end() :]
        script = rest.split()[0] if rest.split() else ""
    script = regex.sub(r"(\.\d+)$", "", script)
    if script == "sh":
        for line in lines:
            if match := _EXEC.search(line):
                script = match[1]
                break
    if script == "osascript" and "-l" in first:
        return None
    return basename(script) or None


_EMACS = regex.compile(
    r"(?i)-\*-(?:[ \t]*(?:([^:;\s]+)[ \t]+-\*-|([^:;\s]*[^-*:;\s])-\*-)"
    r"|(?:.*?[ \t;])?[ \t]*mode[ \t]*:[ \t]*(?:([^:;\s]+)[ \t;].*?-\*-|([^:;\s]*[^-*:;\s])-\*-))"
)
_VIM = regex.compile(
    r"(?:(?:^|[ \t])(?:vi(?:m(?:[<=>]?[0-9]+)?)?|Vim(?:[<=>]?[0-9]+)?)|[ \t]ex):.*?"
    r"\b(?:filetype|ft|syntax)[ \t]*=(\w+)(?=[\s:]|\Z)",
    regex.MULTILINE,
)


def _modeline(start: str, end: str) -> list[str]:
    """Langage déclaré pour Emacs ou Vim dans les premières ou dernières lignes."""
    head, tail = "\n".join(start.split("\n", 5)[:5]), "\n".join(end.splitlines()[-5:])
    if "UseVimball" in head or ("-*-" not in head + tail and "vi" not in (head + tail).lower() and "ex:" not in head + tail):
        return []
    for pattern in (_EMACS, _VIM):
        try:
            match = pattern.search(head + "\n" + tail, timeout=_RULE_TIMEOUT)
        except TimeoutError:
            match = None
        if match:
            alias = next(filter(None, match.groups()), "").lower()
            return [_data()["aliases"][alias]] if alias in _data()["aliases"] else []
    return []


def _text(content: bytes) -> str:
    return content.decode("utf-8", "replace").replace("\r\n", "\n")


def _narrow(candidates: list[str], found: list[str]) -> list[str]:
    return ([name for name in candidates if name in found] if candidates else found) or candidates


_MANPAGE = regex.compile(r"(?i)\.(?:[1-9](?:[a-z_][a-z_0-9]*)?|0p|n|man|mdoc)(?:\.in)?$")


def candidate_languages(path: str, content: bytes | None = None) -> list[str]:
    """Langages possibles, un seul dès qu'une règle tranche."""
    name = basename(path)
    lowered = name.lower()
    text = None if content is None else _text(content[:_READ_BYTES])
    candidates = _modeline(text, _text(content[-_TAIL_BYTES:])) if text else []
    if len(candidates) == 1:
        return candidates
    candidates = _narrow(candidates, _data()["filenames"].get(name, []))
    if len(candidates) != 1 and text and (interpreter := _interpreter(text)):
        candidates = _narrow(candidates, _data()["interpreters"].get(interpreter, []))
    generic = lowered.endswith(tuple(_data()["generic"]))
    if len(candidates) != 1 and not generic:
        candidates = _narrow(candidates, _by_extension(lowered))
    if not candidates and text and "<?xml version=" in "\n".join(text.split("\n", 2)[:2]):
        return ["XML"]
    if not candidates and _MANPAGE.search(name):
        candidates = ["Roff Manpage", "Roff"]
    if len(candidates) != 1 and text:
        candidates = _by_rules(lowered, text) or candidates
    return candidates


# Dossiers de dépendances ou de fichiers produits : comptés à part, jamais attribués au projet.
IGNORED_FOLDERS = frozenset(
    "node_modules vendor dist build target out coverage __pycache__ .git .pytest_cache .nyc_output"
    " .venv .vscode .idea .vs __MACOSX".split()
)
_BINARY_EXTENSIONS = tuple(
    ".png .jpg .jpeg .gif .webp .ico .bmp .avif .heic .pdf .zip .gz .tgz .bz2 .xz .7z .rar .jar .war .aar .apk"
    " .class .exe .dll .so .dylib .pdb .pyc .whl .woff .woff2 .ttf .otf .eot .mp3 .mp4 .mov .avi"
    " .wav .ogg .webm .sqlite .keystore .jks .p12 .pfx .snk .nupkg .docx .xlsx .pptx".split()
)
# Sens courant d'une extension partagée, quand ni le contenu ni le reste du projet ne tranchent.
_USUAL = {
    ".b": "Brainfuck", ".cfg": "INI", ".frag": "GLSL", ".h": "C", ".m": "Objective-C", ".mm": "Objective-C++", ".md": "Markdown",
    ".pl": "Perl", ".properties": "Java Properties", ".r": "R", ".rs": "Rust", ".sql": "SQL", ".t": "Perl",
    ".ts": "TypeScript", ".tsx": "TSX", ".cs": "C#", ".php": "PHP", ".yml": "YAML",
}
_MAX_LISTED = 200
# Au-delà, un fichier est jugé sur son début seulement.
_MAX_READ = 1024 * 1024


@dataclass
class ProjectLanguages:
    """Chaque fichier est rangé dans une seule case : la somme donne le total du projet."""

    files: dict[str, str] = field(default_factory=dict)
    unrecognized: list[str] = field(default_factory=list)
    binary: int = 0
    empty: int = 0
    ignored: int = 0

    @property
    def counts(self) -> list[tuple[str, int]]:
        """(langage, fichiers), les langages de programmation d'abord, puis du plus au moins présent."""
        order = {"programming": 0, "markup": 1, "data": 2, "prose": 3}
        groups = _data()["groups"]
        found = Counter(groups.get(name, name) for name in self.files.values())
        return sorted(found.items(), key=lambda item: (order[language_type(item[0])], -item[1], item[0]))

    @property
    def names(self) -> list[str]:
        """Langages du projet. Les formats de données et la documentation ne comptent qu'à défaut de code."""
        code = [name for name, _ in self.counts if language_type(name) in ("programming", "markup")]
        return code or [name for name, _ in self.counts]

    def as_json(self) -> dict:
        return {
            "names": self.names,
            "languages": [
                {"name": name, "type": language_type(name), "files": count} for name, count in self.counts
            ],
            "unrecognized": sorted(self.unrecognized)[:_MAX_LISTED],
            "unrecognized_count": len(self.unrecognized),
            "binary": self.binary,
            "empty": self.empty,
            "ignored": self.ignored,
            "total": len(self.files) + len(self.unrecognized) + self.binary + self.empty + self.ignored,
        }


def _suffix(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def _choose(path: str, candidates: list[str], same_suffix: Counter, project: Counter) -> str:
    """Départage par le sens courant de l'extension, les fichiers voisins, puis la popularité."""
    if basename(path).lower().startswith("proguard") and "Proguard" in candidates:
        return "Proguard"
    if (usual := _USUAL.get(_suffix(path))) in candidates:
        return usual
    popular = _data()["popular"]
    return max(
        candidates,
        key=lambda name: (same_suffix[name], project[name], name in popular, -candidates.index(name)),
    )


def analyze_files(paths: Iterable[str], read: Read) -> ProjectLanguages:
    """Langage de chaque fichier. `read` renvoie le contenu, tronqué si le fichier est très gros."""
    report = ProjectLanguages()
    undecided: dict[str, list[str]] = {}
    for path in paths:
        if IGNORED_FOLDERS.intersection(path.split("/")[:-1]):
            report.ignored += 1
            continue
        if path.lower().endswith(_BINARY_EXTENSIONS):
            report.binary += 1
            continue
        content = read(path)
        if not content:
            report.empty += 1
            continue
        utf16 = content.startswith((b"\xff\xfe", b"\xfe\xff"))
        if utf16:
            content = content.decode("utf-16", "replace").encode()
        elif b"\0" in content[:_READ_BYTES]:
            report.binary += 1
            continue
        candidates = candidate_languages(path, content)
        if len(candidates) == 1:
            report.files[path] = candidates[0]
        elif candidates:
            undecided[path] = candidates
        else:
            report.unrecognized.append(path)
    if undecided:
        project = Counter(report.files.values())
        by_suffix: dict[str, Counter] = {}
        for path, name in report.files.items():
            by_suffix.setdefault(_suffix(path), Counter())[name] += 1
        for path, candidates in undecided.items():
            suffix = _suffix(path)
            report.files[path] = _choose(
                path, candidates, by_suffix.get(suffix, Counter()) if suffix else Counter(), project
            )
    return report


def analyze_folder(root: str | Path) -> ProjectLanguages:
    root = Path(root)

    def paths():
        for folder, folders, names in os.walk(root):
            folders[:] = [name for name in folders if name != ".git"]
            for name in names:
                file = Path(folder) / name
                if file.is_file() and not file.is_symlink():
                    yield file.relative_to(root).as_posix()

    def read(path: str) -> bytes:
        try:
            with open(root / path, "rb") as file:
                return file.read(_MAX_READ)
        except OSError:
            return b""

    return analyze_files(paths(), read)


def analyze_archive(file) -> ProjectLanguages:
    with zipfile.ZipFile(file) as archive:

        def read(path: str) -> bytes:
            with archive.open(path) as content:
                return content.read(_MAX_READ)

        entries = validate_zip(archive)
        return analyze_files((item.filename for item in entries if not item.is_dir()), read)
