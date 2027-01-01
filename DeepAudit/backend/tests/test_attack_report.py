"""Rapport d'attaque : contenu orienté exploitation, et rien d'inventé hors des charges d'essai génériques."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services import attack_report
from app.services.report_locale import ReportLocale


def _task(**c):
    return SimpleNamespace(**{"model_name": "modele-commun", "branch_name": "main", "total_files": 3, "analyzed_files": 3, "target_files": None,
        "started_at": datetime(2026, 12, 29, 18, 0, tzinfo=UTC), "completed_at": datetime(2026, 12, 29, 19, 0, tzinfo=UTC),
        "status": "completed", "engine_version": "v2", "engine_mode": "standard", "id": "abcd1234", **c})


def _project(**c):
    return SimpleNamespace(**{"name": "Boutique", "description": "Vente en ligne.", "source_type": "repository",
        "repository_url": "https://user:secret@git.example.test/boutique.git", "programming_languages": '["Python"]', **c})


def _finding(**c):
    return {"title": "Injection SQL", "severity": "critical", "vulnerability_type": "sql_injection", "cwe_id": "CWE-89",
        "file_path": "app/produits.py", "line_start": 41, "line_end": 42, "symbol_name": "rechercher",
        "evidence_chain": [
            {"step": 1, "role": "source", "file_path": "app/produits.py", "line_start": 38, "code_snippet": "q = request.args.get('q')", "explanation": "Entrée par GET /produits."},
            {"step": 2, "role": "sink", "file_path": "app/produits.py", "line_start": 41, "code_snippet": "base.execute(sql)", "explanation": "Collé sans paramètre."}],
        "attack_preconditions": "Aucun : accessible sans compte.", "impact": "Lecture de toutes les tables.",
        "suggestion": "Requête paramétrée.", "verification_tier": "tier_c_static", **c}


def _context(findings, locale="fr", task=None, project=None):
    return attack_report.report_context(task or _task(), project or _project(), findings, ReportLocale(locale))


def test_sections_and_entry_points():
    ctx = _context([_finding()])
    item = ctx["findings"][0]
    assert ctx["count"] == 1 and ctx["spread"] == [("Critique", 1)]
    # Le point d'entrée à tester vient de l'étape « source », pas du point dangereux.
    assert "app/produits.py, ligne 38" in item["entry"]["where"] and "GET /produits" in item["entry"]["what"]
    assert ctx["entrypoints"] == ["app/produits.py, ligne 38"]
    # Le scénario reprend les conditions puis la chaîne, dans l'ordre.
    assert item["scenario"][0].startswith("Prérequis") and "Entrée" in item["scenario"][1] and "dangereux" in item["scenario"][2].lower()
    assert "OR '1'='1" in item["probe"]["send"] and item["impact"] == ["Lecture de toutes les tables."]


@pytest.mark.parametrize("kind, cwe, needle", [
    ("sql_injection", "", "OR '1'='1"), ("", "CWE-79", "<script>"), ("idor", "", "id voisin"),
    ("", "CWE-918", "169.254.169.254"), ("command_injection", "", "; id"), ("", "CWE-22", "etc/passwd"),
])
def test_probe_by_type_or_cwe(kind, cwe, needle):
    item = _context([_finding(vulnerability_type=kind, cwe_id=cwe)])["findings"][0]
    assert needle in item["probe"]["send"]


def test_unknown_type_has_no_invented_probe():
    item = _context([_finding(vulnerability_type="logic_error", cwe_id="CWE-840")])["findings"][0]
    assert item["probe"] is None


def test_the_repository_token_is_never_shown():
    ctx = _context([_finding()])
    assert "secret" not in ctx["source"]


def test_executed_attacks_are_marked_and_output_shown():
    item = _context([_finding(verification_tier="tier_b_script", poc_output="GET /x → 200 fuite")])["findings"][0]
    assert item["executed"] is True and item["poc_output"] is not None


def test_it_renders_to_pdf():
    assert attack_report.render(_context([_finding(), _finding(severity="high", vulnerability_type="xss", cwe_id="CWE-79", title="XSS")])).startswith(b"%PDF-")


def test_no_classification_word():
    from jinja2 import Environment, FileSystemLoader

    page = Environment(loader=FileSystemLoader(attack_report._HERE), autoescape=True).get_template("template.html")
    assert all("confiden" not in page.render(**_context([_finding()], locale)).lower() for locale in ("fr", "en"))


def test_english_locale():
    item = _context([_finding()], locale="en")["findings"][0]
    assert "How to exploit" not in str(item) and "Prerequisite" in item["scenario"][0]


def test_the_logo_is_on_every_page():
    """Le logo est dans l'en-tête, que WeasyPrint répète : chaque page doit le dessiner."""
    from weasyprint import HTML

    drawn = []
    write = HTML.write_pdf

    def keep(self, target, **options):
        drawn.extend(self.render(font_config=options.get("font_config")).pages)
        return write(self, target, **options)

    with patch.object(HTML, "write_pdf", keep):
        attack_report.render(_context([_finding(), _finding(), _finding()]))

    def images(box):
        found = getattr(box, "element_tag", "") == "img"
        return found + sum(images(child) for child in getattr(box, "children", []) or [])

    assert len(drawn) > 1 and all(images(page._page_box) >= 1 for page in drawn)
