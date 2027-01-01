"""Rapport d'attaque : un PDF court et concret. Pour chaque faille, comment un attaquant l'exploite,
le point d'entrée à tester et une charge d'essai, selon le contexte de l'application.

Il ne réécrit rien : chaque phrase vient de l'audit (chaîne de preuves, conditions, impact, PoC).
La seule chose ajoutée est une charge d'essai générique par type de faille, pour guider le test manuel.
"""

import base64
import io
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from app.services.branding import Brand
from app.services.code_review_report import (
    _ASSETS,
    _LEVELS,
    _ROLES,
    _clean,
    _count,
    _lines,
    _moment,
    _names,
    _paragraphs,
    _repository,
    _short,
    _snippet,
)
from app.services.code_review_report import (
    _HERE as _REPORT_DIR,
)
from app.services.report_locale import ReportLocale

_HERE = Path(__file__).parent

# Charge d'essai générique par famille de faille, et ce qu'il faut observer. Jamais une attaque prête :
# de quoi vérifier soi-même la faille sur une copie de test de l'application.
_PROBES: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {
    "sql_injection": (("Ajouter une apostrophe puis «\u00a0' OR '1'='1\u00a0» dans le champ.", "Add a quote then \"' OR '1'='1\" in the field."),
                      ("Une erreur SQL, ou plus de résultats que prévu.", "A SQL error, or more rows than expected.")),
    "nosql_injection": (("Envoyer un objet à la place du texte, par exemple {\"$ne\": null}.", "Send an object instead of text, e.g. {\"$ne\": null}."),
                        ("La requête renvoie des données sans le bon identifiant.", "The query returns data without the right id.")),
    "xss": (("Saisir <script>alert(1)</script> dans le champ, puis afficher la page.", "Enter <script>alert(1)</script>, then open the page."),
            ("Le script s'exécute dans le navigateur.", "The script runs in the browser.")),
    "command_injection": (("Ajouter «\u00a0; id\u00a0» ou «\u00a0| id\u00a0» à la valeur.", "Append \"; id\" or \"| id\" to the value."),
                          ("La sortie d'une commande système apparaît.", "The output of a system command appears.")),
    "code_injection": (("Envoyer une petite expression du langage, par exemple 7*7.", "Send a small language expression, e.g. 7*7."),
                       ("Le résultat calculé (49) apparaît.", "The computed result (49) appears.")),
    "path_traversal": (("Mettre ../../etc/passwd (ou ..\\\\ sous Windows) dans le nom de fichier.", "Use ../../etc/passwd (or ..\\\\ on Windows) as the file name."),
                       ("Le contenu d'un fichier hors du dossier prévu.", "The content of a file outside the intended folder.")),
    "ssrf": (("Donner une adresse interne comme http://169.254.169.254/ ou http://localhost/.", "Give an internal address like http://169.254.169.254/ or http://localhost/."),
             ("Le serveur va chercher l'adresse interne.", "The server fetches the internal address.")),
    "idor": (("Remplacer l'identifiant par celui d'un autre compte (id voisin).", "Replace the id with another account's id (a nearby id)."),
             ("Les données d'un autre utilisateur s'affichent.", "Another user's data is shown.")),
    "auth_bypass": (("Appeler le point d'entrée sans être connecté, ou avec un compte sans droit.", "Call the entry point while logged out, or with an unprivileged account."),
                    ("L'action réussit alors qu'elle devrait être refusée.", "The action succeeds when it should be refused.")),
    "xxe": (("Envoyer un XML avec une entité externe (<!ENTITY ...>).", "Send XML with an external entity (<!ENTITY ...>)."),
            ("Un fichier du serveur revient dans la réponse.", "A server file comes back in the response.")),
    "deserialization": (("Envoyer un objet sérialisé modifié à la place de l'objet attendu.", "Send a tampered serialized object instead of the expected one."),
                        ("Un comportement inattendu, ou l'exécution de code.", "Unexpected behaviour, or code execution.")),
    "open_redirect": (("Mettre une adresse externe (https://exemple-attaquant.test) dans le paramètre.", "Put an external address (https://attacker-example.test) in the parameter."),
                      ("Le site redirige vers l'adresse externe.", "The site redirects to the external address.")),
    "sensitive_data_exposure": (("Déclencher une erreur, ou lire la réponse brute du point d'entrée.", "Trigger an error, or read the raw response of the entry point."),
                                ("Des détails techniques ou des données sensibles apparaissent.", "Technical details or sensitive data appear.")),
}
_CWE_FAMILY = {"89": "sql_injection", "943": "nosql_injection", "79": "xss", "78": "command_injection", "94": "code_injection",
               "22": "path_traversal", "918": "ssrf", "639": "idor", "287": "auth_bypass", "862": "auth_bypass",
               "863": "auth_bypass", "611": "xxe", "502": "deserialization", "601": "open_redirect", "209": "sensitive_data_exposure", "200": "sensitive_data_exposure"}


def _family(finding: dict[str, Any]) -> str | None:
    kind = _clean(finding.get("vulnerability_type")).lower().replace("-", "_").replace(" ", "_")
    if kind in _PROBES:
        return kind
    digits = "".join(ch for ch in _clean(finding.get("cwe_id")) if ch.isdigit())
    return _CWE_FAMILY.get(digits)


def _entry(chain: list[dict[str, Any]], t: ReportLocale) -> dict[str, Any] | None:
    """Le point d'entrée à tester : la première étape où la donnée du visiteur entre."""
    source = next((step for step in chain if step.get("role") == "source"), chain[0] if chain else None)
    if not source:
        return None
    return {
        "where": _lines({"file_path": source.get("file_path"), "line_start": source.get("line_start"), "line_end": source.get("line_end")}, t),
        "what": _clean(source.get("explanation")),
        "code": _snippet(source.get("file_path"), source.get("code_snippet"), source.get("line_start")),
    }


def _scenario(finding: dict[str, Any], chain: list[dict[str, Any]], t: ReportLocale) -> list[str]:
    """Le scénario d'attaque, en étapes, à partir de ce que l'audit a établi. Rien n'est inventé."""
    steps: list[str] = []
    for line in _paragraphs(finding.get("attack_preconditions")):
        steps.append(t(f"Prérequis : {line}", f"Prerequisite: {line}"))
    hops = [step for step in sorted(chain, key=lambda s: s.get("step") or 0) if _clean(step.get("explanation"))]
    for step in hops:
        role = t(*_ROLES[step["role"]]) if step.get("role") in _ROLES else ""
        where = _clean(step.get("file_path"))
        steps.append(f"{role} — {where} : {_clean(step.get('explanation'))}" if role else _clean(step.get("explanation")))
    steps += [_clean(step) for step in finding.get("poc_steps") or [] if _clean(step)]
    return steps


def _finding(number: int, finding: dict[str, Any], t: ReportLocale) -> dict[str, Any]:
    level = str(finding.get("severity") or "").lower()
    level = level if level in _LEVELS else "info"
    chain = [step for step in finding.get("evidence_chain") or [] if isinstance(step, dict)]
    family = _family(finding)
    probe = _PROBES.get(family) if family else None
    return {
        "id": f"VULN-{number:02d}",
        "title": " ".join(_clean(finding.get("title")).split()) or t("Vulnérabilité", "Vulnerability"),
        "level": level,
        "level_name": t(*_LEVELS[level]),
        "where": _lines(finding, t),
        "meta": [value for value in (_clean(finding.get("vulnerability_type")), _clean(finding.get("cwe_id")), _clean(finding.get("symbol_name"))) if value],
        "entry": _entry(chain, t),
        "scenario": _scenario(finding, chain, t),
        "probe": {"send": t(*probe[0]), "watch": t(*probe[1])} if probe else None,
        "poc_code": _snippet("", finding.get("poc_code"), None, t("Charge utilisée pendant l'audit", "Payload used during the audit")),
        "poc_output": _snippet("result.txt", finding.get("poc_output"), None, t("Résultat observé", "Observed result")),
        "impact": _paragraphs(finding.get("impact")) or _paragraphs(finding.get("description")),
        "fix": _short(finding.get("suggestion"), 300) if _clean(finding.get("suggestion")) else "",
        "executed": finding.get("verification_tier") in ("tier_a_poc", "tier_b_script"),
    }


def report_context(task: Any, project: Any, findings: list[dict[str, Any]], t: ReportLocale) -> dict[str, Any]:
    rank = {level: place for place, level in enumerate(_LEVELS)}
    ordered = sorted(findings, key=lambda item: rank.get(str(item.get("severity") or "").lower(), len(rank)))
    items = [_finding(number, finding, t) for number, finding in enumerate(ordered, 1)]
    # Les points d'entrée réellement touchés : de quoi savoir où attaquer dans cette application.
    entrypoints = list(dict.fromkeys(item["entry"]["where"] for item in items if item["entry"] and item["entry"]["where"]))
    spread = [(t(*_LEVELS[level]), count) for level in _LEVELS if (count := sum(item["level"] == level for item in items))]
    source = _repository(project.repository_url) if project.source_type != "zip" else ""
    return {
        "t": t,
        "title": t("Rapport d'attaque", "Attack report"),
        "subtitle": t("Failles exploitables et points à tester", "Exploitable findings and points to test"),
        "project": " ".join(_clean(project.name).split()),
        "date": _moment(task.completed_at, t) or _moment(task.started_at, t),
        "context": _paragraphs(project.description),
        "languages": _names(project.programming_languages),
        "source": source or t("Archive ZIP", "ZIP archive"),
        "branch": _clean(task.branch_name) if source else "",
        "model": _clean(task.model_name),
        "count": len(items),
        "spread": spread,
        "entrypoints": entrypoints[:12],
        "more_entrypoints": max(0, len(entrypoints) - 12),
        "findings": items,
        "warning": t(
            "À n'utiliser que sur une copie de test de l'application, avec autorisation. Ces tests peuvent créer ou modifier des données.",
            "Use only on a test copy of the application, with authorization. These tests may create or change data.",
        ),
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

    html = Environment(loader=FileSystemLoader(_HERE), autoescape=True).get_template("template.html")
    output = io.BytesIO()
    HTML(string=html.render(**context), url_fetcher=fetch).write_pdf(output, font_config=FontConfiguration())
    return output.getvalue()


def generate(task: Any, project: Any, findings: list[dict[str, Any]], *, locale: str = "fr", brand: Brand = Brand()) -> bytes:
    return render(report_context(task, project, findings, ReportLocale(locale)) | brand.report_logo, brand.logo_png)
