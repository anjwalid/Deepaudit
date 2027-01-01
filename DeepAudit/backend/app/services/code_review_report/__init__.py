"""Rapport PDF de revue de code, dans la présentation des rapports d'Astoria."""

import base64
import io
import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup
from pygments.lexers import TextLexer, get_lexer_for_filename, guess_lexer
from pygments.styles import get_style_by_name
from pygments.util import ClassNotFound

from app.services.branding import Brand
from app.services.report_locale import ReportLocale

_HERE = Path(__file__).parent
_ASSETS = {
    "cover.png": "image/png",
    "logo.png": "image/png",
    "Selawik-Regular.ttf": "font/ttf",
    "Selawik-Bold.ttf": "font/ttf",
}
_STYLE = get_style_by_name("one-dark")
_LEVELS = {
    "critical": ("Critique", "Critical"),
    "high": ("Haute", "High"),
    "medium": ("Moyenne", "Medium"),
    "low": ("Faible", "Low"),
    "info": ("Information", "Info"),
}
_ROLES = {
    "source": ("Entrée", "Source"),
    "propagator": ("Passage", "Propagation"),
    "sanitizer_bypass": ("Contrôle insuffisant", "Weak control"),
    "sink": ("Point dangereux", "Sink"),
}
_TIERS = {
    "tier_a_poc": ("Attaque exécutée", "Attack executed"),
    "tier_b_script": ("Script exécuté", "Script executed"),
    "tier_c_static": ("Lecture du code", "Code reading"),
    "legacy_verified": ("Vérifiée", "Verified"),
}
_VERDICTS = {
    "accepted": ("Confirmée", "Confirmed"),
    "downgraded": ("Confirmée, criticité baissée", "Confirmed, severity lowered"),
}
# Texte officiel de l'entreprise pour chaque niveau. Vide : le rapport montre seulement les niveaux.
DEFINITIONS: dict[str, str] = {}
_VERSION = "V1"


def _clean(value: Any) -> str:
    # Ces caractères de contrôle ne s'impriment pas.
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(value or "").replace("\r\n", "\n"))
    # Un guillemet français reste sur la même ligne que son mot.
    return text.strip().replace("« ", "«\u00a0").replace(" »", "\u00a0»")


def _paragraphs(value: Any) -> list[str]:
    return [part.strip() for part in _clean(value).split("\n") if part.strip()]


def _short(value: Any, limit: int = 220) -> str:
    """La première phrase, pour le tableau de synthèse."""
    text = re.sub(r"[ \t\n]+", " ", _clean(value))
    first = re.split(r"(?<=[.!?]) (?=[A-ZÀ-Ý])", text, maxsplit=1)[0]
    return first if len(first) <= limit else first[:limit].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _colored(path: str, code: str) -> list[Markup]:
    """Une ligne de code colorée par élément, selon l'extension du fichier."""
    try:
        lexer = (
            get_lexer_for_filename(path, stripnl=False, ensurenl=False)
            if path
            else guess_lexer(code, stripnl=False, ensurenl=False)
        )
    except ClassNotFound:
        lexer = TextLexer(stripnl=False, ensurenl=False)
    lines = [Markup("")]
    for kind, text in lexer.get_tokens(code):
        while kind not in _STYLE._styles:
            kind = kind.parent
        color = _STYLE.style_for_token(kind)["color"] or "d4d4d4"
        for number, part in enumerate(text.split("\n")):
            if number:
                lines.append(Markup(""))
            if part:
                lines[-1] += Markup('<span style="color:#{}">{}</span>').format(color, part)
    return lines


def _window(
    path: str, code: str, gutter: list[str], classes: list[str] | None = None, label: str = ""
) -> Markup:
    """« • nom du fichier », puis le code dans une fenêtre d'éditeur. C'est du texte : net, et copiable."""
    rows = Markup("").join(
        Markup('<div class="{}"><b>{}</b>{}</div>').format(name, mark, line or Markup("&nbsp;"))
        for name, mark, line in zip(classes or [""] * len(gutter), gutter, _colored(path, code), strict=False)
    )
    return Markup(
        '<ul><li>{}</li></ul><div class="window"><div class="bar"><i style="background:#ff5f56"></i>'
        '<i style="background:#ffbd2e"></i><i style="background:#27c93f"></i></div><div class="code">{}</div></div>'
    ).format(label or path, rows)


def _snippet(path: Any, code: Any, start: Any, label: str = "") -> Markup | None:
    text = str(code or "").replace("\r\n", "\n").strip("\n")
    if not text.strip():
        return None
    count = text.count("\n") + 1
    first = start if isinstance(start, int) and start > 0 else None
    return _window(_clean(path), text, [str(first + n) if first else "" for n in range(count)], label=label)


def _fixes(diff: Any, path: Any) -> list[Markup]:
    """Un correctif peut toucher plusieurs fichiers : une fenêtre pour chacun, avec ses lignes + et -."""
    lines = str(diff or "").replace("\r\n", "\n").strip("\n").split("\n")
    if lines and lines[0].startswith("```"):
        lines = lines[1:-1] if lines[-1].startswith("```") else lines[1:]
    if not any(line.strip() for line in lines):
        return []
    files: list[tuple[str, list[str]]] = [(_clean(path), [])]
    number = 0
    while number < len(lines):
        line = lines[number]
        following = lines[number + 1] if number + 1 < len(lines) else ""
        if line.startswith("--- ") and following.startswith("+++ "):
            named = line if following.startswith("+++ /dev/null") else following
            files.append((re.sub(r"^(?:[ab]/)", "", named[4:].split("\t")[0].strip()), []))
            number += 2
            continue
        if not line.startswith(("diff --git ", "index ", "\\ No newline")):
            files[-1][1].append(line)
        number += 1
    shots = []
    for name, rows in files:
        rows = [row for index, row in enumerate(rows) if index or not row.startswith("@@")]
        if not any(row.strip() for row in rows):
            continue
        if not any(row.startswith(("+", "-")) for row in rows):
            shots.append(_window(name, "\n".join(rows), [""] * len(rows)))
            continue
        signs = ["…" if row.startswith("@@") else row[:1].strip() for row in rows]
        code = "\n".join("" if row.startswith("@@") else row[1:] for row in rows)
        shots.append(
            _window(name, code, signs, [{"+": "plus", "-": "minus"}.get(sign, "") for sign in signs])
        )
    return shots


def _lines(finding: dict[str, Any], t: ReportLocale) -> str:
    path = _clean(finding.get("file_path")) or "—"
    start, end = finding.get("line_start"), finding.get("line_end")
    if not start:
        return path
    if end and end != start:
        return f"{path}, {t('lignes', 'lines')} {start} {t('à', 'to')} {end}"
    return f"{path}, {t('ligne', 'line')} {start}"


def _finding(number: int, finding: dict[str, Any], t: ReportLocale) -> dict[str, Any]:
    level = str(finding.get("severity") or "").lower()
    level = level if level in _LEVELS else "info"
    tier, verdict = finding.get("verification_tier"), finding.get("critic_verdict")
    confidence = finding.get("critic_confidence") or finding.get("ai_confidence")
    chain = [step for step in finding.get("evidence_chain") or [] if isinstance(step, dict)]
    steps = [
        (
            t(*_ROLES[step["role"]]) if step.get("role") in _ROLES else "",
            _clean(step.get("explanation")),
            shot,
        )
        for step in sorted(chain, key=lambda step: step.get("step") or 0)
        if (shot := _snippet(step.get("file_path"), step.get("code_snippet"), step.get("line_start")))
    ]
    if not steps and (
        shot := _snippet(finding.get("file_path"), finding.get("code_snippet"), finding.get("line_start"))
    ):
        steps = [("", "", shot)]
    title = " ".join(_clean(finding.get("title")).split())
    return {
        "id": f"VULN-{number:02d}",
        "title": title,
        "level": level,
        "level_name": t(*_LEVELS[level]),
        "short": _short(finding.get("description") or title),
        "description": _paragraphs(finding.get("description") or title),
        "target": _filled(
            [
                (t("Emplacement", "Location"), _lines(finding, t)),
                (t("Fonction", "Function"), _clean(finding.get("symbol_name"))),
                (t("Type", "Type"), _clean(finding.get("vulnerability_type"))),
                ("CWE", _clean(finding.get("cwe_id"))),
                (t("Vérification", "Verification"), t(*_TIERS.get(tier, ("Non vérifiée", "Not verified")))),
                (
                    t("Avis du relecteur", "Reviewer verdict"),
                    t(*_VERDICTS[verdict]) if verdict in _VERDICTS else "",
                ),
                (t("Confiance", "Confidence"), f"{confidence * 100:.0f} %" if confidence else ""),
            ]
        ),
        "is_verified": bool(finding.get("is_verified")),
        "conditions": _paragraphs(finding.get("attack_preconditions")),
        "review": _paragraphs(finding.get("critic_reasoning")),
        "proof_steps": [_clean(step) for step in finding.get("poc_steps") or [] if _clean(step)],
        "proofs": [
            shot
            for shot in (
                _snippet("", finding.get("poc_code"), None, t("Code de l'attaque", "Attack code")),
                _snippet(
                    "result.txt", finding.get("poc_output"), None, t("Résultat obtenu", "Observed result")
                ),
            )
            if shot
        ],
        "impact": _paragraphs(finding.get("impact")),
        "steps": steps,
        "advice": _paragraphs(finding.get("suggestion")),
        "fixes": _fixes(finding.get("fix_code"), finding.get("file_path")),
    }


def _names(value: Any) -> str:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return _clean(value)
    return ", ".join(_clean(item) for item in value) if isinstance(value, list) else ""


def _moment(value: datetime | None, t: ReportLocale) -> str:
    if value is None:
        return ""
    moment = value.astimezone(UTC) if value.tzinfo else value
    return moment.strftime(f"%d/%m/%Y {t('à', 'at')} %H:%M UTC")


def _verification(findings: list[dict[str, Any]], t: ReportLocale) -> str:
    executed = sum(item.get("verification_tier") in ("tier_a_poc", "tier_b_script") for item in findings)
    if executed:
        return t(
            f"{executed} sur {len(findings)} vérifiée(s) par exécution, le reste par lecture du code",
            f"{executed} of {len(findings)} verified by execution, the rest by reading the code",
        )
    if all(item.get("verification_tier") == "tier_c_static" for item in findings):
        return t("Lecture du code, sans exécution", "Code reading, without execution")
    verified = sum(bool(item.get("is_verified")) for item in findings)
    return t(f"{verified} sur {len(findings)} vérifiée(s)", f"{verified} of {len(findings)} verified")


def _duration(task: Any) -> str:
    if not (task.started_at and task.completed_at):
        return ""
    seconds = round((task.completed_at - task.started_at).total_seconds())
    hours, minutes = divmod(max(seconds, 0) // 60, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min {max(seconds, 0) % 60} s"


def _count(value: Any) -> str:
    return f"{value:,}".replace(",", "\u202f") if value else ""


def _repository(url: Any) -> str:
    # Le jeton d'accès au dépôt n'est pas un résultat de l'audit.
    return re.sub(r"//[^/@]*@", "//", _clean(url))


def _filled(rows: Iterable[tuple[str, Any]]) -> list[tuple[str, Any]]:
    return [(name, value) for name, value in rows if value]


def report_context(
    task: Any, project: Any, author: str, findings: list[dict[str, Any]], t: ReportLocale
) -> dict[str, Any]:
    rank = {level: place for place, level in enumerate(_LEVELS)}
    ordered = sorted(findings, key=lambda item: rank.get(str(item.get("severity") or "").lower(), len(rank)))
    items = [_finding(number, finding, t) for number, finding in enumerate(ordered, 1)]
    sections = [
        ("context", t("Contexte", "Context")),
        ("scope", t("Périmètre d'audit", "Audit scope")),
        ("conditions", t("Conditions d'audit", "Audit conditions")),
        (
            "method",
            t(
                "Méthodologie de classification des vulnérabilités",
                "Vulnerability classification method",
            ),
        ),
        ("summary", t("Synthèse des vulnérabilités", "Vulnerability summary")),
        ("details", t("Vulnérabilités recensées", "Vulnerabilities found")),
    ]
    source = _repository(project.repository_url) if project.source_type != "zip" else ""
    total = task.total_files or 0
    return {
        "t": t,
        "title": t("Rapport de revue de code", "Code review report"),
        "project": " ".join(_clean(project.name).split()),
        "company": "",  # le nom réglé dans Administration, ajouté par generate()
        "version": _VERSION,
        "date": datetime.now().strftime("%d/%m/%Y"),
        "author": _clean(author) or "—",
        "sections": sections if items else sections[:-1],
        "context": _paragraphs(project.description)
        or [t("Le projet n'a pas de description.", "This project has no description.")],
        "scope": _filled(
            [
                (t("Projet", "Project"), _clean(project.name)),
                (t("Source du code", "Code source"), source or t("Archive ZIP", "ZIP archive")),
                (t("Branche", "Branch"), _clean(task.branch_name) if source else ""),
                (t("Langages", "Languages"), _names(project.programming_languages)),
                (
                    t("Fichiers analysés", "Files analyzed"),
                    f"{task.analyzed_files or 0} {t('sur', 'of')} {total}" if total else "",
                ),
                (t("Fichiers choisis", "Selected files"), _names(task.target_files)),
                (t("Hors périmètre", "Out of scope"), _names(task.exclude_patterns)),
            ]
        ),
        "conditions": _filled(
            [
                (
                    t("Type d'audit", "Audit type"),
                    t("Boîte blanche, à partir du code source", "White box, from the source code"),
                ),
                (t("Début", "Start"), _moment(task.started_at, t)),
                (t("Fin", "End"), _moment(task.completed_at, t)),
                (t("Durée", "Duration"), _duration(task)),
                (
                    t("État", "Status"),
                    "" if task.status == "completed" else t("Audit non terminé", "Audit not finished"),
                ),
                (
                    t("Moteur", "Engine"),
                    f"DeepAudit {_clean(task.engine_version)}, mode {_clean(task.engine_mode)}",
                ),
                (t("Modèle d'IA", "AI model"), _clean(task.model_name)),
                (t("Vérification", "Verification"), _verification(findings, t) if items else ""),
                (t("Numéro de l'audit", "Audit ID"), task.id),
                (
                    t("Score de sécurité", "Security score"),
                    f"{task.security_score:.0f} / 100" if task.security_score is not None else "",
                ),
                (t("Faux positifs écartés", "Rejected false positives"), _count(task.findings_rejected_fp)),
                (
                    t("Parties analysées", "Slices completed"),
                    f"{task.slices_completed or 0} {t('sur', 'of')} {task.slices_total}"
                    if task.slices_total
                    else "",
                ),
                (
                    t("Alertes des outils triées", "Tool signals triaged"),
                    f"{task.signals_triaged or 0} {t('sur', 'of')} {task.signals_total}"
                    if task.signals_total
                    else "",
                ),
                (t("Tours des agents", "Agent iterations"), _count(task.total_iterations)),
                (t("Appels d'outils", "Tool calls"), _count(task.tool_calls_count)),
                ("Tokens", _count(task.tokens_used)),
                (t("Message de l'audit", "Audit message"), _clean(task.error_message)),
            ]
        ),
        "levels": [
            (level, t(*names))
            for level, names in _LEVELS.items()
            if level != "info" or any(item["level"] == "info" for item in items)
        ],
        "definitions": DEFINITIONS,
        "spread": [
            (level, t(*names), len(same), sum(item["is_verified"] for item in same))
            for level, names in _LEVELS.items()
            if (same := [item for item in items if item["level"] == level]) or level != "info"
        ],
        "findings": items,
    }


def render(context: dict[str, Any], logo_png: str | None = None) -> bytes:
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration
    from weasyprint.urls import URLFetcherResponse

    def fetch(url: str):
        # Un rapport contient du texte venu du code audité : aucune autre ressource n'est lue.
        name = url.removeprefix("asset:")
        if not url.startswith("asset:") or name not in _ASSETS:
            raise ValueError("Le rapport n'accepte que ses propres images et polices")
        data = (
            base64.b64decode(logo_png)
            if name == "logo.png" and logo_png
            else (_HERE / "assets" / name).read_bytes()
        )
        return URLFetcherResponse(url, data, headers={"Content-Type": _ASSETS[name]})

    html = Environment(loader=FileSystemLoader(_HERE), autoescape=True).get_template("template.html")
    output = io.BytesIO()
    HTML(string=html.render(**context), url_fetcher=fetch).write_pdf(output, font_config=FontConfiguration())
    return output.getvalue()


def generate(
    task: Any,
    project: Any,
    author: str,
    findings: list[dict[str, Any]],
    *,
    locale: str = "fr",
    brand: Brand = Brand(),
) -> bytes:
    context = report_context(task, project, author, findings, ReportLocale(locale))
    return render(context | brand.report_logo | {"company": brand.name}, brand.logo_png)
