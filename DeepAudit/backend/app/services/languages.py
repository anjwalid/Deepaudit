"""Reconnaissance des langages, pour ne jamais les demander à l'utilisateur."""

import json
import re
from itertools import islice

from sqlalchemy import case, select, update

from app.models.project import Project
from app.services.linguist import ProjectLanguages
from app.utils.file_extensions import get_language_from_path

AUTO = "auto"
UNKNOWN = "text"


async def save_project_languages(db, project_id: str, report: ProjectLanguages) -> None:
    """Enregistre le bilan. Un choix fait à la main n'est jamais remplacé. L'appelant valide la transaction."""
    if not report.files:
        return
    # Une ligne déjà verrouillée ailleurs est laissée telle quelle : cette information ne doit bloquer personne.
    free = await db.scalar(
        select(Project.id).where(Project.id == project_id).with_for_update(skip_locked=True, key_share=True)
    )
    if free is None:
        return
    await db.execute(
        update(Project)
        .where(Project.id == project_id)
        .values(
            language_report=json.dumps(report.as_json(), ensure_ascii=False),
            programming_languages=case(
                (Project.languages_manual.is_(True), Project.programming_languages),
                else_=json.dumps(report.names, ensure_ascii=False),
            ),
            updated_at=Project.updated_at,
        )
        .execution_options(synchronize_session=False)
    )


_SHEBANG = re.compile(r"\A#!.*\b(python|node|deno|bash|sh|zsh|ruby|php)")
_SHEBANG_LANGUAGE = {
    "node": "javascript", "deno": "typescript", "bash": "shell", "sh": "shell", "zsh": "shell",
}
# (poids, motif) : 5 = propre au langage, 1 à 2 = simple indice.
_CLUES = {
    language: [(weight, re.compile(pattern)) for weight, pattern in clues]
    for language, clues in {
        "python": [
            (4, r"^(?:async )?def \w+\(.*(?:\).*:|,|\()\s*(?:#.*)?$"),
            (3, r"^(?:if|elif|for|while|with|except|try|else|finally)\b[^{};]*:\s*(?:#.*)?$"),
            (4, r"^from [\w.]+ import "),
            (2, r"^import [\w.]+(?: as \w+)?(?:, [\w.]+)*\s*(?:#.*)?$"),
            (3, r"^class \w+(?:\([^)]*\))?:\s*$"),
            (3, r"\bself\.\w|\b__\w+__\b"),
            (1, r"^print\(|\bNone\b|\belif\b"),
        ],
        "javascript": [
            (3, r"\brequire\(\s*['\"]|\bmodule\.exports\b|^export (?:default|const|function|class|\{)"),
            (3, r"^import (?:[\w*{][^;]*? from )?['\"]"),
            (2, r"^(?:const|let|var) [\w{\[][^:=\n]*=(?!=)"),
            (2, r"\bfunction\b\s*\*?\s*\w*\([^:$&)]*\)\s*\{"),
            (2, r"=>\s*[{(\w]"),
            (3, r"===|!==|\bconsole\.(?:log|error|warn)\("),
            (3, r"\b(?:document|window|process\.env|JSON)\.\w|\btypeof\b|\bundefined\b"),
        ],
        "java": [
            (5, r"^import (?:static )?(?:java|javax|jakarta|org|com|io)\.[\w.]+(?:\.\*)?;"),
            (4, r"^package [\w.]+;"),
            (2, r"^(?:public |protected |private |abstract |final |static )+(?:class|interface|enum|record) \w+"),
            (3, r"\bSystem\.(?:out|err)\.print|\bpublic static void main\(String"),
            (3, r"^@(?:Override|Autowired|Test|Entity|RestController|Service|Nullable)\b"),
            (2, r"\) throws \w|\bfinal \w+[\w<>, ]* \w+ ?[=;]|\bboolean \w|\bString \w+\s*[=;,)]"),
            (1, r"\b(?:extends|implements) \w"),
        ],
        "go": [
            (5, r"^package \w+\s*(?://.*)?$"),
            (5, r"^func (?:\(\w* ?\*?[\w\[\]]+\) )?\w+[\[(].*\{\s*$"),
            (3, r"\b\w+(?:, \w+)* := "),
            (4, r"\bif err != nil\b|\bfmt\.\w+\(|\bdefer \w"),
            (3, r"^type \w+ (?:struct|interface|func)\b"),
            (3, r"^import (?:\(|\")"),
        ],
        "rust": [
            (4, r"^(?:pub(?:\([\w:]+\))? )?(?:async |unsafe |const )*fn \w+.*(?:->|[{(,]\s*$)"),
            (4, r"^(?:pub )?use (?:std|crate|super|self|\w+)::"),
            (4, r"\blet mut \w|^impl\b[^;]*\{|^#!?\[\w+"),
            (3, r"\b(?:println|format|vec|panic|assert|assert_eq|write)!\s*[(\[]"),
            (3, r"&mut |&'\w+ |\.unwrap\(\)|\b(?:Some|Ok|Err)\("),
            (2, r"^(?:pub )?(?:mod \w+|struct \w+|enum \w+|trait \w+)|\bmatch \w[^{\n]*\{"),
        ],
        "cpp": [
            (5, r"^#\s*(?:include\s*[<\"]|ifndef |ifdef |pragma |define \w)"),
            (4, r"\bstd::|^using namespace \w+;|^template\s*<|^(?:public|private|protected):\s*$"),
            (3, r"\b(?:printf|malloc|free|memcpy|strcpy|sizeof|scanf|strlen)\s*\("),
            (3, r"^(?:static |const |unsigned |extern |inline )*(?:int|void|char|bool|double|float|size_t|struct \w+)\s*\*?\s*\w+(?:::\w+)?\("),
            (3, r"\w->\w+[^;{]*;|^typedef |\bnullptr\b|^struct \w+ \*"),
        ],
        "csharp": [
            (5, r"^(?:global )?using (?:static )?[A-Z][\w.]*(?: = [\w.<>]+)?;"),
            (4, r"^namespace [A-Z][\w.]*\s*[;{]?\s*$"),
            (5, r"\{ get; |\bget;|\bConsole\.(?:Write|Read)"),
            (4, r"\b(?:public|private|protected|internal) (?:static |async |override |virtual |sealed |readonly |partial )*(?:string|Task|IEnumerable|IActionResult|bool|object)\b"),
            (3, r"\binternal (?:static |sealed |abstract )*(?:class|interface|struct)|\bforeach \(var |\bsealed (?:class|record)|\bpartial class"),
            (2, r"^///? <|^\[\w+(?:\(.*\))?\]\s*$|\bstring \w+\s*[=;,)]|\bnameof\("),
        ],
        "php": [
            (12, r"<\?(?:php\b|=)"),
            (5, r"\$\w+->\w|^\$\w+ = |\$\w+\['"),
            (2, r"\$\w+[,;)\]]"),
            (3, r"^(?:public |private |protected |static )*function &?\w+\(.*\$\w|\$_(?:GET|POST|SESSION|SERVER|REQUEST)\b"),
            (2, r"^echo\b.*;\s*$|^use [\w\\]+\\[\w\\]+;|^namespace [\w\\]+;"),
        ],
        "ruby": [
            (4, r"^def (?:self\.)?\w+[?!]?(?:[ (][^{}:]*)?\s*$"),
            (3, r"^end\s*$"),
            (4, r"^require(?:_relative)? ['\"]"),
            (3, r"^(?:attr_(?:accessor|reader|writer)|include [A-Z]|module [A-Z]\w*(?:::\w+)*\s*$|class [A-Z][\w:]*(?: < [\w:]+)?\s*$)"),
            (3, r"\bdo(?: \|[^|]+\|)?\s*$|\{ ?\|[\w, ]+\||\.nil\?|\.each\b"),
            (1, r"^puts |^(?:unless|elsif) |:\w+ =>|@\w+ = "),
        ],
        "swift": [
            (5, r"^import (?:Foundation|UIKit|SwiftUI|Combine|XCTest|AppKit|Darwin)\b"),
            (4, r"\bfunc \w+(?:<[^>]+>)?\([^)]*\)(?:\s*(?:async|throws|rethrows))*(?:\s*->\s*[^{]+)?\s*\{"),
            (4, r"\b(?:guard|if) let \w|\bguard .* else \{"),
            (3, r"^(?:(?:public|private|fileprivate|open|internal|static|@\w+)\s+)*(?:extension|protocol|struct|enum|actor) \w+[^;]*\{\s*$"),
            (3, r"^(?:(?:public|private|fileprivate|static|weak|lazy|@\w+)\s+)*(?:let|var) \w+\s*:\s*\[?[A-Z][\w<>\[\]:? ]*(?:\s*=[^;]*|\s*\{.*)?$"),
            (2, r"\b\w+\(\w+: [^){}]*\)[^;{]*$|^(?:let|var) \w+ = [^;]*$"),
            (3, r"\btry[?!]|\bas[?!] |\bself\?\.|\binit\(.*\)\s*(?:throws )?\{|@(?:State|Published|objc|escaping|discardableResult)\b|\bnil\b.*\{$"),
        ],
        "kotlin": [
            (5, r"\bfun (?:<[^>]+> )?(?:[\w<>?]+\.)?\w+\("),
            (4, r"^package [\w.]+\s*$"),
            (3, r"^import (?:kotlin|java|org|com|io|androidx?|okio|okhttp3|javax)[\w.]*(?:\.\*)?(?: as \w+)?\s*$"),
            (4, r"\b(?:data|sealed|inline|value|open|internal) (?:class|interface|object) \w|\bcompanion object\b|\boverride (?:fun|val|suspend)\b"),
            (2, r"^(?:(?:private|internal|public|override|lateinit|const|protected)\s+)*va[lr] \w+(?:\s*:\s*[\w<>?, .]+)?(?:\s*=|\s*$| by )"),
            (3, r"\?\.let\b|!!\.|\bwhen ?(?:\(.*\) ?)?\{|\?:|\blistOf\(|\bmutable\w+Of\(|^object \w"),
        ],
        "sql": [
            (3, r"(?i)^(?:select\b(?!\s*[({=])|from \w+(?:\.\w+)?(?: \w+)?;?\s*$)"),
            (6, r"(?i)^(?:select\b.*\bfrom \w|insert into |update \w+\s+set |delete from |create (?:or replace )?(?:table|view|index|function|procedure|unique)|alter table |drop table )"),
            (2, r"(?i)^(?:where|group by|order by|(?:left |inner )?join|values)\b"),
        ],
        "shell": [
            (3, r"^(?:if|elif|while) \[\[? .*\]\]?|^(?:fi|done|esac)\s*(?:;;)?$|;\s*(?:then|do)\s*$"),
            (3, r"^(?:export \w+=|set -[eux]+|source |echo |sudo |apt-get |\w+=\$\()"),
            (2, r"\$\{\w+[}:%#]|\"\$\w+\"|\$[1-9@?]"),
        ],
        "html": [(12, r"(?i)^<(?:!doctype html|html)\b"), (3, r"(?i)^</?(?:div|body|head|span|table|form|script)\b[^>]*>\s*$")],
    }.items()
}
_TYPESCRIPT = re.compile(
    r"^(?:export |declare |default )*(?:interface \w+[^;(]*\{|type \w+(?:<[^=]+>)? =|enum \w+ \{|namespace \w)"
    r"|^import type |^(?:private|public|protected) (?:readonly |static |async )*\w+[?!]?\s*[:(]"
    r"|\b(?:const|let|var) \w+\s*:\s*[\w{\[(]"
    r"|[(,]\s*(?:\.\.\.)?\w+\??\s*:\s*(?:string|number|boolean|any|unknown|void|never|Record|Array|Promise|Partial|[A-Z]\w*)\b(?!\s*[(.'\"])[^{}]*\)?[^{}]*(?:=>|\{|,|;)"
    r"|\)\s*:\s*(?:string|number|boolean|any|unknown|void|never|Promise<|[A-Z]\w*(?:<|\[|\s*(?:\{|=>)))"
    r"|\bas (?:const|any|unknown|string|number)\b|\bsatisfies [A-Z]",
)
_MIN_SCORE = 4
# Le texte vient de l'utilisateur : lignes courtes et en nombre limité, pour un temps de calcul borné.
_MAX_LINES = 600
_MAX_LINE_LENGTH = 240


def _code_lines(code: str) -> list[str]:
    lines, in_comment = [], False
    for raw in code[: _MAX_LINES * _MAX_LINE_LENGTH].splitlines():
        line = raw[:_MAX_LINE_LENGTH].strip()
        if in_comment:
            _, closed, line = line.partition("*/")
            in_comment = not closed
            line = line.strip()
        elif line.startswith("/*"):
            in_comment = "*/" not in line
            continue
        if line and not in_comment and not line.startswith("//"):
            lines.append(line)
    return lines[:_MAX_LINES]


def _hits(pattern: re.Pattern, lines: list[str]) -> int:
    return sum(1 for _ in islice(filter(pattern.search, lines), 4))


def detect_code_language(code: str, filename: str | None = None) -> str:
    """Langage d'un extrait : l'extension si le fichier est connu, sinon les tournures du code."""
    if filename and (language := get_language_from_path(filename)) != UNKNOWN:
        return language
    if shebang := _SHEBANG.match(code[:200]):
        return _SHEBANG_LANGUAGE.get(shebang[1], shebang[1])
    if code.lstrip()[:1] in ("{", "["):
        try:
            json.loads(code)
            return "json"
        except (ValueError, RecursionError):
            pass
    lines = _code_lines(code.lstrip("\ufeff"))
    scores = {
        language: sum(weight * _hits(pattern, lines) for weight, pattern in clues)
        for language, clues in _CLUES.items()
    }
    typescript = _hits(_TYPESCRIPT, lines)
    scores["javascript"] += 2 * typescript
    best = max(scores, key=scores.get)
    if scores[best] < _MIN_SCORE:
        return UNKNOWN
    return "typescript" if best == "javascript" and typescript else best
