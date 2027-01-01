"""PDF de suivi : ce qui est corrigé, ce qui reste, et ce qui n'a pas pu être vérifié.

Aucun script d'attaque ici : ce rapport est fait pour être partagé, les détails sont dans le rapport d'attaque.
"""

import base64
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from app.models.fix_review import FixReviewStatus, FixVerdict
from app.services.branding import Brand
from app.services.code_review_report import _ASSETS, _LEVELS, _clean, _moment, _paragraphs, _snippet
from app.services.code_review_report import _HERE as _REPORT_DIR
from app.services.report_locale import ReportLocale
from app.utils.redaction import redact_secrets

from .verifier import is_secret

_HERE = Path(__file__).parent
_LONG = 60

VERDICTS = {
    FixVerdict.FIXED: ("Corrigée", "Fixed"),
    FixVerdict.STILL_PRESENT: ("Toujours là", "Still present"),
    FixVerdict.NEEDS_REVIEW: ("À vérifier", "To check"),
    None: ("Non vérifiée", "Not checked"),
}
METHODS = {
    "test": ("Attaque rejouée dans la sandbox", "Attack replayed in the sandbox"),
    "reading": ("Lecture du code", "Code reading"),
}
# Pourquoi le programme a rendu le résultat plus prudent que l'IA, ou ce qu'il reste à faire.
NOTES = {
    "no_proof": ("L'IA n'a pas donné de preuve qui existe dans le code.", "The AI gave no proof that exists in the code."),
    "proof_is_not_code": ("La preuve citée est un commentaire, une documentation ou un test.", "The quoted proof is a comment, documentation or a test."),
    "no_protection_named": ("L'IA n'a pas dit quelle protection bloque l'attaque.", "The AI did not name the protection."),
    "old_code_found": ("L'ancien code fautif existe encore dans le projet.", "The old vulnerable code still exists in the project."),
    "partly_fixed": ("Correction partielle : au moins un chemin reste ouvert.", "Partial fix: at least one path is still open."),
    "attack_succeeded": ("L'attaque a réussi pendant l'essai.", "The attack succeeded during the test."),
    "attack_not_observed": ("L'essai de l'attaque n'a pas abouti : le résultat vient de la lecture du code.", "The attack test did not complete: this result comes from reading the code."),
    "attack_failed_without_protection": ("L'attaque a échoué sans protection visible dans le code.", "The attack failed but no protection was found in the code."),
    "some_quotes_removed": ("Une citation introuvable dans le code a été retirée.", "A quote not found in the code was removed."),
    "second_check_agrees": ("Confirmé par un deuxième agent.", "Confirmed by a second agent."),
    "second_check_disagrees": ("Le deuxième agent n'est pas d'accord avec le premier.", "The second agent disagrees with the first."),
    "second_check_failed": ("La contre-vérification n'a pas donné de résultat.", "The second check gave no result."),
    "second_check_proved": ("Un deuxième agent a réussi l'attaque.", "A second agent succeeded with the attack."),
    "rotate_secret": ("Retirer le secret du code ne suffit pas : il a pu être copié, il faut aussi le changer.", "Removing the secret from the code is not enough: it may have been copied, so it must also be changed."),
    "found_again": ("L'audit des nouveautés a retrouvé cette faille.", "The audit of new code found this flaw again."),
}
WARNINGS = {
    "sandbox_unavailable": ("La sandbox n'était pas disponible : les attaques n'ont pas été rejouées.", "The sandbox was unavailable: attacks were not replayed."),
    "new_code_incomplete": ("L'audit des nouveautés est incomplet.", "The audit of new code is incomplete."),
    "source_changed_during_audit": ("Le code du projet a changé pendant le suivi.", "The project's code changed during the follow-up."),
}


def _level(value: Any) -> str:
    level = str(value or "").lower()
    return level if level in _LEVELS else "info"


def _where(file: str | None, line: int | None, t: ReportLocale) -> str:
    return f"{file}, {t('ligne', 'line')} {line}" if file and line else file or ""


def _masked(code: str | None, secret: bool) -> str:
    """Un secret trouvé dans l'ancien code ne doit pas repartir dans un rapport partagé."""
    text = redact_secrets(code or "")
    return re.sub(r"""(["'])(?:(?!\1).){4,}\1""", r"\1[REDACTED]\1", text) if secret else text


def _item(number: int, item: Any, t: ReportLocale) -> dict[str, Any]:
    old, secret = item.snapshot or {}, is_secret(item.snapshot or {})
    level, final = _level(old.get("severity")), item.final_verdict
    proof = [
        {"where": _where(q.get("file"), q.get("line"), t), "code": _snippet(q.get("file"), _masked(q.get("code"), secret and final != FixVerdict.FIXED), q.get("line"))}
        for q in (item.evidence or [])[:3]
    ]
    manual = None
    if item.manual_verdict:
        manual = {
            "ai": t(*VERDICTS[item.verdict]), "human": t(*VERDICTS[item.manual_verdict]), "by": _clean(item.manual_by),
            "date": _moment(item.manual_at, t), "comment": _paragraphs(item.manual_comment),
        }
    notes = [t(*NOTES[note]) for note in item.notes or [] if note in NOTES]
    if item.regression and final == FixVerdict.STILL_PRESENT:
        notes.insert(0, t("Cette faille était corrigée dans la version précédente : elle est réapparue.", "This flaw was fixed in the previous version: it came back."))
    return {
        "id": f"F-{number:02d}", "title": " ".join(_clean(old.get("title")).split()), "level": level, "level_name": t(*_LEVELS[level]),
        "verdict": final or "unchecked", "verdict_name": t(*VERDICTS[final]), "regression": item.regression,
        "previous": t(*VERDICTS[item.previous_verdict]) if item.previous_verdict else t("Présente", "Present"),
        "method": t(*METHODS[item.method]) if item.method in METHODS and item.verdict else "",
        "where": _where(old.get("file"), old.get("line"), t),
        "before": _snippet(old.get("file"), _masked(old.get("code"), secret), old.get("code_line") or old.get("line")),
        "proof": proof, "reasoning": _paragraphs(item.reasoning), "notes": notes, "manual": manual,
        "remaining": [_clean(path) for path in item.remaining or []] if final != FixVerdict.FIXED else [],
        "fix": _paragraphs(old.get("suggestion")) if final in (FixVerdict.STILL_PRESENT, FixVerdict.NEEDS_REVIEW) else [],
        "error": _clean(item.error_message) if final is None else "",
    }


def _new(number: int, finding: Any, t: ReportLocale) -> dict[str, Any]:
    level = _level(finding.severity)
    return {
        "id": f"N-{number:02d}", "title": " ".join(_clean(finding.title).split()), "level": level, "level_name": t(*_LEVELS[level]),
        "where": _where(finding.file_path, finding.line_start, t),
        "code": _snippet(finding.file_path, redact_secrets(finding.code_snippet or ""), finding.line_start),
        "description": _paragraphs(finding.description), "fix": _paragraphs(finding.suggestion),
    }


def _names(values: list[str], t: ReportLocale) -> list[str]:
    left = len(values) - _LONG
    return values[:_LONG] + ([t(f"et {left} autres", f"and {left} more")] if left > 0 else [])


def report_context(
    review: Any, project: Any, new: list[Any], *, author: str = "", base_date: datetime | None = None, t: ReportLocale
) -> dict[str, Any]:
    items = [_item(number, item, t) for number, item in enumerate(review.items, 1)]
    found = [_new(number, finding, t) for number, finding in enumerate(new, 1)]
    total = {key: sum(item["verdict"] == key for item in items) for key in (*FixVerdict.ALL, "unchecked")}
    rank = {level: place for place, level in enumerate(_LEVELS)}
    todo = [item | {"kind": item["verdict"], "kind_name": item["verdict_name"]} for item in items if item["verdict"] != FixVerdict.FIXED]
    todo += [item | {"kind": "new", "kind_name": t("Nouvelle", "New")} for item in found]
    order = {"still_present": 0, "new": 0, "needs_review": 1, "unchecked": 2}
    todo.sort(key=lambda item: (rank[item["level"]], order[item["kind"]]))

    checked_fixes, checked_new = review.mode in ("both", "fixes"), review.mode in ("both", "new")
    open_items = [item for item in todo if item["kind"] in ("still_present", "new")]
    critical = sum(item["level"] == "critical" for item in open_items)
    if checked_fixes and items:
        sentence = t(
            f"{total['fixed']} faille{'s' if total['fixed'] > 1 else ''} sur {len(items)} corrigée{'s' if total['fixed'] > 1 else ''}.",
            f"{total['fixed']} of {len(items)} flaws fixed.",
        )
    else:
        sentence = t("Seules les nouveautés ont été auditées.", "Only new code was audited.") if not checked_fixes else ""
    if critical:
        sentence += " " + t(
            f"Il reste {critical} faille{'s' if critical > 1 else ''} critique{'s' if critical > 1 else ''}.",
            f"{critical} critical flaw{'s' if critical > 1 else ''} left.",
        )
    elif open_items:
        sentence += " " + t(f"Il reste {len(open_items)} faille{'s' if len(open_items) > 1 else ''} à corriger.", f"{len(open_items)} left to fix.")

    changes = review.changes or {}
    limits = [t(*WARNINGS[code]) for code in review.warnings or [] if code in WARNINGS]
    if checked_fixes and total["unchecked"]:
        limits.append(t(f"{total['unchecked']} ancienne(s) faille(s) n'ont pas été vérifiée(s).", f"{total['unchecked']} old flaw(s) were not checked."))
    if checked_fixes and any(item.method == "reading" for item in review.items):
        limits.append(t(
            "Les résultats « Lecture du code » n'ont pas été prouvés par un essai. Relisez au moins les failles critiques.",
            "“Code reading” results were not proven by a test. Review at least the critical flaws yourself.",
        ))
    if not checked_new:
        limits.append(t("Les nouveautés n'ont pas été auditées.", "New code was not audited."))
    if changes.get("dependencies"):
        limits.append(t(
            "Les bibliothèques changées sont listées, mais leurs failles connues n'ont pas été recherchées.",
            "Changed libraries are listed, but their known vulnerabilities were not looked up.",
        ))
    limits.append(t(
        "Une protection placée hors du code, comme un pare-feu, n'est pas visible par cet outil.",
        "A protection outside the code, such as a firewall, is not visible to this tool.",
    ))
    before, now = f"v{review.number - 1}", f"v{review.number}"
    return {
        "t": t, "title": t("Suivi des corrections", "Fix follow-up"), "project": " ".join(_clean(project.name).split()),
        "before": before, "now": now, "author": _clean(author),
        "facts": [(label, value) for label, value in (
            (t("Version de départ", "Starting version"), f"{before}{', ' + _moment(base_date, t) if base_date else ''}"),
            (t("Version vérifiée", "Checked version"), f"{now}{', ' + _clean(review.source_label) if review.source_label else ''}"),
            (t("Branche", "Branch"), _clean(review.branch_name)),
            (t("Suivi lancé par", "Run by"), _clean(author)),
            (t("Terminé le", "Finished"), _moment(review.completed_at, t)),
            (t("Modèle d'IA", "AI model"), _clean(review.model_name)),
        ) if value],
        "incomplete": review.status != FixReviewStatus.COMPLETED or bool(checked_fixes and total["unchecked"]) or "new_code_incomplete" in (review.warnings or []),
        "sentence": sentence.strip(), "total": total, "new_count": len(found), "items": items, "todo": todo, "new": found,
        "checked_fixes": checked_fixes, "checked_new": checked_new, "limits": limits,
        "routes": _names([f"{r['label']} ({r['file']})" for r in changes.get("routes_added", ())], t),
        "added": len(changes.get("added", ())), "modified": len(changes.get("modified", ())), "deleted": len(changes.get("deleted", ())),
        "dependencies": changes.get("dependencies", ())[:_LONG],
    }


def render(context: dict[str, Any], logo_png: str | None = None) -> bytes:
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration
    from weasyprint.urls import URLFetcherResponse

    def fetch(url: str):
        name = url.removeprefix("asset:")
        if not url.startswith("asset:") or name not in _ASSETS:
            raise ValueError("Le rapport n'accepte que ses propres images et polices")
        data = base64.b64decode(logo_png) if name == "logo.png" and logo_png else (_REPORT_DIR / "assets" / name).read_bytes()
        return URLFetcherResponse(url, data, headers={"Content-Type": _ASSETS[name]})

    html = Environment(loader=FileSystemLoader(_HERE), autoescape=True).get_template("report.html")
    output = io.BytesIO()
    HTML(string=html.render(**context), url_fetcher=fetch).write_pdf(output, font_config=FontConfiguration())
    return output.getvalue()


def generate(
    review: Any, project: Any, new: list[Any], *, author: str = "", base_date: datetime | None = None,
    locale: str = "fr", brand: Brand = Brand(),
) -> bytes:
    context = report_context(review, project, new, author=author, base_date=base_date, t=ReportLocale(locale))
    return render(context | brand.report_logo, brand.logo_png)
