"""Rapport PDF de revue de code : contenu, secrets, correctifs et valeurs non fiables."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services import code_review_report as report
from app.services.report_locale import ReportLocale


def _task(**changes):
    return SimpleNamespace(**{
        "branch_name": "main", "analyzed_files": 3, "total_files": 4, "target_files": None,
        "exclude_patterns": ["tests/"], "started_at": datetime(2026, 12, 26, 14, 10, tzinfo=UTC),
        "completed_at": datetime(2026, 12, 26, 15, 32, tzinfo=UTC), "status": "completed",
        "engine_version": "v2", "engine_mode": "standard", **changes,
    })


def _project(**changes):
    return SimpleNamespace(**{
        "name": "Portail", "description": "Premier.\n\nSecond.", "source_type": "repository",
        "repository_url": "https://user:s3cret@git.example.test/portail.git",
        "programming_languages": '["Python"]', **changes,
    })


def _finding(**changes):
    return {
        "title": "Injection SQL", "severity": "high", "description": "Le nom est ajouté. Suite du texte.",
        "file_path": "api/comptes.py", "line_start": 41, "line_end": 44, "impact": "Lire tous les comptes.",
        "evidence_chain": [
            {"step": 2, "file_path": "db.py", "line_start": 18, "code_snippet": "base.execute(sql)", "explanation": "Envoi"},
            {"step": 1, "file_path": "api/comptes.py", "line_start": 41, "code_snippet": "def f(nom):\n    return nom", "explanation": "Entrée"},
        ],
        "suggestion": "Utiliser des paramètres.", "fix_code": None, **changes,
    }


def _context(findings, locale="fr", task=None, project=None):
    return report.report_context(task or _task(), project or _project(), "Sara", findings, ReportLocale(locale))


def _html(context):
    from weasyprint import HTML

    with patch("weasyprint.HTML", wraps=HTML) as page:
        assert report.render(context).startswith(b"%PDF-")
    return page.call_args.kwargs


def test_sections_follow_the_template():
    html = _html(_context([_finding()]))["string"]
    wanted = [
        "RAPPORT DE REVUE DE CODE :", "Suivi des versions", "Sommaire", ">Classification du document</h1>",
        '<span class="secret">confidentiel</span>', ">Contexte</h1>", "d&#39;audit</h1>", ">Synthèse des vulnérabilités</h1>",
        ">Vulnérabilités recensées</h1>", "VULN-01 : Injection SQL", "Cible impactée", "Impact", "Détails", "Recommandation",
    ]
    places = [html.index(text) for text in wanted]
    assert places == sorted(places) and "GENERAL INTERNE" not in html


def test_order_steps_and_levels():
    context = _context([_finding(severity="low"), _finding(severity="critical"), _finding(severity="info")])
    assert [(f["id"], f["level_name"]) for f in context["findings"]] == [
        ("VULN-01", "Critique"), ("VULN-02", "Faible"), ("VULN-03", "Information"),
    ]
    assert [text for text, _ in context["findings"][0]["steps"]] == ["Entrée", "Envoi"]
    assert context["findings"][0]["short"] == "Le nom est ajouté."
    assert context["findings"][0]["target"] == "api/comptes.py, lignes 41 à 44"
    assert [level for level, _ in _context([_finding()])["levels"]] == ["critical", "high", "medium", "low"]


def test_every_snippet_has_its_file_name_and_line_numbers():
    shot = _context([_finding()])["findings"][0]["steps"][0][1]
    assert shot.startswith("<ul><li>api/comptes.py</li></ul>") and "<b>41</b>" in shot and "<b>42</b>" in shot


def test_secrets_never_reach_the_pdf():
    step = {"step": 1, "file_path": "c.yml", "line_start": 1, "code_snippet": 'password: "Tr0ub4dor3x"', "explanation": 'password="Tr0ub4dor3x"'}
    context = _context([_finding(evidence_chain=[step], fix_code='-password: "Tr0ub4dor3x"\n+password: ${DB_PASSWORD}', description='password="Tr0ub4dor3x"')])
    assert "Tr0ub4dor3x" not in str(context) and "s3cret" not in str(context) and "[REDACTED]" in str(context)


def test_audited_code_stays_text_and_loads_nothing():
    evil = '</div><img src="file:///etc/passwd"><script>x</script>{{ 7*7 }}'
    kwargs = _html(_context([_finding(title=evil, impact=evil, evidence_chain=[{"step": 1, "file_path": evil, "code_snippet": evil, "explanation": evil}])],
                            project=_project(name=evil)))
    assert '<img src="file' not in kwargs["string"] and "<script>" not in kwargs["string"]
    assert kwargs["url_fetcher"]("asset:logo.png")
    for url in ("file:///etc/passwd", "https://example.invalid/x.png", "asset:../__init__.py"):
        with pytest.raises(ValueError):
            kwargs["url_fetcher"](url)


def test_fix_on_several_files():
    diff = "```diff\n--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n x = 1\n-y = 2\n+y = 3\n@@ -9 +9 @@\n+z = 4\n--- a/old.ts\n+++ /dev/null\n-gone();\n```"
    first, second = report._fixes(diff, "a.py")
    assert first.startswith("<ul><li>a.py</li>") and second.startswith("<ul><li>old.ts</li>")
    assert first.count('class="plus"') == 2 and first.count('class="minus"') == 1 and "@@" not in first and "```" not in first
    assert report._fixes(None, "a.py") == [] and report._fixes("  \n", "a.py") == []
    assert 'class="plus"' not in report._fixes("x = 1", "a.py")[0]


def test_old_or_empty_audits():
    old = _context([_finding(impact=None, evidence_chain=None, code_snippet="x()", suggestion=None)])
    assert "<h3>Impact</h3>" not in _html(old)["string"] and len(old["findings"][0]["steps"]) == 1
    empty = _html(_context([], project=_project(description=None, source_type="zip"), task=_task(status="failed", total_files=0, completed_at=None)))["string"]
    assert "Aucune vulnérabilité" in empty and "Archive ZIP" in empty and "Audit non terminé" in empty
    assert 'href="#details"' not in empty and "pas de description" in empty


def test_english():
    html = _html(_context([_finding()], "en-US"))["string"]
    assert '<html lang="en">' in html and "CODE REVIEW REPORT" in html and "Vulnerabilities found" in html and "Vulnérabilités" not in html
