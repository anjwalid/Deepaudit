"""Morceau 3 : le contrôle des preuves et les règles du verdict, sans IA."""

import pytest

from app.services.audit_engine.intelligence import CodeIndex
from app.services.fix_tracking.evidence import Place, check_quote, find_copies, find_function
from app.services.fix_tracking.verifier import FixSubmission, decide, group_items, is_secret

from .piege import FLAWS, GOOD, V2, write


@pytest.fixture
def index(tmp_path):
    with CodeIndex(write(tmp_path / "v2", V2)) as index:
        index.build()
        yield index


def test_every_good_answer_quotes_real_code(index):
    for key, answer in GOOD.items():
        for path, line, code in answer.get("evidence", ()):
            assert check_quote(index, path, line, code), (key, path, line)


@pytest.mark.parametrize(("path", "line", "code", "expected"), [
    ("depot.py", 1, 'return db.execute(requete, {"nom": nom}).fetchall()', 10),  # mauvaise ligne : corrigée
    ("depot.py", 10, '   10| return db.execute(requete, {"nom": nom}).fetchall()', 10),  # numéros de l'outil
    ("depot.py", 9, 'requete   =  "SELECT id, nom FROM produits WHERE visible = 1 AND nom = :nom"\nreturn db.execute(requete, {"nom": nom}).fetchall()', 9),
    ("depot.py", 10, "return db.execute(nettoyer(requete))", None),  # inventé
    ("absent.py", 1, "import os", None),
    ("../../etc/passwd", 1, "root:x:0:0", None),
    ("depot.py", 1, "db", None),  # trop court pour prouver quelque chose
    ("depot.py", 1, "   ", None),
])
def test_quotes_are_checked_against_the_files(index, path, line, code, expected):
    place = check_quote(index, path, line, code)
    assert (place.line_start if place else None) == expected


def test_old_code_is_found_after_a_move_and_absent_after_removal(index):
    assert [p.file_path for p in find_copies(index, FLAWS["ssrf"]["code_snippet"])] == ["services/images.py"]
    assert find_copies(index, FLAWS["cmd"]["code_snippet"]) == []
    assert find_copies(index, FLAWS["sql"]["code_snippet"]) == []
    assert find_copies(index, None) == [] and find_copies(index, "x = 1") == []
    assert find_function(index, "depot.supprimer_compte", "depot.py")[0]["file_path"] == "depot.py"
    assert find_function(index, None, None) == [] and find_function(index, "a'; DROP", None) == []


PLACE = [Place("a.py", 3, 3, "verifier(x)")]


def answer(**values):
    return FixSubmission(**{"finding_id": "f", "verdict": "fixed", "basis": "protection", "reasoning": "r", **values})


@pytest.mark.parametrize(("values", "places", "executed", "verdict", "method"), [
    # Le tableau montré à Walid : lecture × essai de l'attaque.
    ({"attack_result": "blocked"}, PLACE, True, "fixed", "test"),
    ({}, PLACE, False, "fixed", "reading"),
    ({"attack_result": "succeeded"}, PLACE, True, "still_present", "test"),
    ({"verdict": "still_present", "attack_result": "blocked"}, PLACE, True, "needs_review", "test"),
    # Sans preuve valable, jamais « corrigée ».
    ({}, [], False, "needs_review", "reading"),
    ({"basis": "none"}, PLACE, False, "needs_review", "reading"),
    ({}, [Place("a.py", 3, 3, "# verifier(x)")], False, "needs_review", "reading"),
    ({}, [Place("LISEZ.md", 3, 3, "verifier(x)")], False, "needs_review", "reading"),
    ({}, [Place("tests/test_a.py", 3, 3, "verifier(x)")], False, "needs_review", "reading"),
    ({"verdict": "still_present"}, [], False, "needs_review", "reading"),
    # À moitié corrigée : toujours là.
    ({"remaining": ["export.py"]}, PLACE, False, "still_present", "reading"),
    # Un essai annoncé mais jamais vu ne compte pas.
    ({"attack_result": "blocked"}, PLACE, False, "fixed", "reading"),
    ({"attack_result": "succeeded", "verdict": "needs_review"}, PLACE, False, "needs_review", "reading"),
    ({"basis": "code_removed"}, [], False, "fixed", "reading"),
    ({"verdict": "needs_review"}, [], False, "needs_review", "reading"),
])
def test_verdict_rules(values, places, executed, verdict, method):
    result = decide(answer(**values), places, executed=executed, output="sortie")
    assert (result.verdict, result.method) == (verdict, method)
    assert bool(result.test_output) == (method == "test")


def test_removed_code_still_somewhere_is_a_doubt():
    result = decide(answer(basis="code_removed"), [], executed=False, copies=[Place("b.py", 7, 7, "eval(x)")])
    assert result.verdict == "needs_review" and result.evidence[0]["file"] == "b.py" and "old_code_found" in result.notes


def test_same_cause_shares_one_agent():
    same = {"file": "a.py", "function": "f", "vulnerability_type": "xss"}
    items = [(str(i), same) for i in range(7)] + [("x", {**same, "function": "g"}), ("y", {"file": "a.py"}), ("z", {"file": "a.py"})]
    assert [len(group) for group in group_items(items)] == [5, 2, 1, 1, 1]


def test_secrets_are_recognised():
    assert is_secret({"cwe_id": "CWE-798"}) and is_secret({"vulnerability_type": "hardcoded_secret"})
    assert not is_secret({"cwe_id": "CWE-89", "vulnerability_type": "sql_injection"})
