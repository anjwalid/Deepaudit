"""Morceau 6 : le PDF dit vrai, reste lisible et ne révèle rien de trop."""

import os
import shutil
import subprocess

import pytest

from app.services.fix_tracking import report, worker

from .faux import good_agent
from .piege import FLAWS, V2
from .test_new_code import auditor
from .test_review_flow import TITLES, checked, create

TEXT = shutil.which("pdftotext")


def text_of(response, tmp_path):
    assert response.headers["content-type"] == "application/pdf" and response.content.startswith(b"%PDF")
    path = tmp_path / "suivi.pdf"
    path.write_bytes(response.content)
    if keep := os.getenv("KEEP_PDF"):
        shutil.copy(path, keep)
    if not TEXT:
        pytest.skip("pdftotext absent")
    return " ".join(subprocess.run([TEXT, "-layout", path, "-"], capture_output=True, text=True, check=True).stdout.split())


async def test_full_report(shop, tmp_path):
    shop.ai.use(good_agent, auditor())
    review = await checked(shop, mode="both")
    item = next(i for i in review["items"] if TITLES[i["title"]] == "idor")
    await shop.call("PATCH", f"/{review['id']}/items/{item['id']}", json={"verdict": "needs_review", "comment": "Voir avec l'équipe réseau"})
    text = text_of(await shop.call("GET", f"/{review['id']}/report", user="viewer"), tmp_path)
    assert "4 failles sur 8 corrigées. Il reste 2 failles critiques." in text
    for flaw in FLAWS.values():
        assert flaw["title"] in text
    for expected in ("Montant négatif accepté", "GET /export/ancien", "/support/titulaire", "IA : Toujours là", "owner : À vérifier",
                     "Voir avec l'équipe réseau", "il faut aussi le changer", "flask", "==3.0.3", "Lecture du code"):
        assert expected in text, expected
    assert "confiden" not in text.lower() and "Rapport incomplet" not in text
    # Ni script d'attaque, ni secret de l'ancien code.
    assert "OR '1'='1" not in text and "pk-exemple" not in text and "REDACTED" in text


async def test_incomplete_report_says_so(shop, tmp_path):
    def broken(task, turn, messages):
        if TITLES[task["findings"][0]["title"]] == "idor":
            raise RuntimeError("connexion coupée")
        return good_agent(task, turn, messages)

    shop.ai.use(broken)
    text = text_of(await shop.call("GET", f"/{(await checked(shop))['id']}/report"), tmp_path)
    assert "Rapport incomplet" in text and "Non vérifiée" in text and "Les nouveautés n'ont pas été auditées" in text


async def test_english_and_access(shop, tmp_path):
    review = await checked(shop)
    text = text_of(await shop.call("GET", f"/{review['id']}/report", params={"locale": "en"}), tmp_path)
    assert "4 of 8 flaws fixed." in text and "Still present" in text and "Corrigée" not in text
    await shop.call("GET", f"/{review['id']}/report", user="outsider", status=403)


async def test_no_report_before_the_start(shop):
    await shop.upload(V2)
    await shop.call("GET", f"/{(await create(shop))['id']}/report", status=409)


async def test_hostile_text_stays_text(shop, tmp_path):
    def hostile(task, turn, messages):
        from .faux import key_of, submission
        from .piege import GOOD

        return [submission(f["finding_id"], {**GOOD[key_of(f)], "reasoning": "<img src='file:///etc/passwd'><script>x</script> & {{ 7*7 }}"})
                for f in task["findings"]]

    shop.ai.use(hostile)
    text = text_of(await shop.call("GET", f"/{(await checked(shop))['id']}/report"), tmp_path)
    assert "<script>x</script>" in text and "{{ 7*7 }}" in text and "root:" not in text


def test_every_note_and_warning_has_words():
    import inspect
    import re

    from app.services.fix_tracking import verifier

    source = inspect.getsource(verifier) + inspect.getsource(worker)
    codes = set(re.findall(r'(?:doubt|notes\.append)\("(\w+)"\)', source)) | set(re.findall(r'\[\*\(old\.notes or \[\]\), "(\w+)"\]', source))
    assert codes and codes <= report.NOTES.keys()
    assert set(re.findall(r'warn\("(\w+)"\)', source)) <= report.WARNINGS.keys()
