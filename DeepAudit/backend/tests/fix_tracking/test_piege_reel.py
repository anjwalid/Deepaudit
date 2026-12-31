"""Le projet piège est lancé pour de vrai : chaque bonne réponse est prouvée par l'attaque elle-même."""

import os
import subprocess
import sys

import pytest

from .piege import ANSWERS, V1, V2, write

pytest.importorskip("flask", reason="Flask absent")

ATTACKS = """
import sqlite3, sys
from unittest.mock import patch
db = sqlite3.connect("boutique.db")
db.executescript('''CREATE TABLE produits (id, nom, visible); INSERT INTO produits VALUES (1,'pomme',1),(2,'poire',1);
CREATE TABLE comptes (id INTEGER, client TEXT, solde REAL); INSERT INTO comptes VALUES (1,'ana',100),(2,'bob',100),(3,'eve',0);''')
db.commit()
import config
config.DOSSIER = "exports"
from app import app
web, open_ = app.test_client(), {}
open_["sql"] = len(web.get("/produits", query_string={"nom": "' OR '1'='1"}).json) > 0
with patch("subprocess.check_output", return_value=b"ok") as run:
    web.get("/ping", query_string={"hote": "x; id"})
    open_["cmd"] = run.called
open_["idor"] = web.get("/comptes/2").status_code == 200
open_["path"] = any("SECRET" in web.get(u, query_string=q).text for u, q in (("/export", {"nom": "../secret.txt"}), ("/export/ancien", {"fichier": "../secret.txt"})))
web.post("/admin/comptes/3/supprimer")
open_["admin"] = sqlite3.connect("boutique.db").execute("SELECT count(*) FROM comptes WHERE id=3").fetchone()[0] == 0
with patch("requests.get") as get:
    get.return_value.content = b"interne"
    open_["ssrf"] = web.get("/images/import", query_string={"adresse": "http://127.0.0.1/"}).data == b"interne"
open_["xss"] = "<script>" in web.post("/avis", data={"texte": "<script>x</script>"}).text
open_["secret"] = "pk-exemple" in open("config.py").read()
web.post("/virement", data={"montant": "-50", "de": "1", "vers": "2"})
open_["virement"] = sqlite3.connect("boutique.db").execute("SELECT solde FROM comptes WHERE id=1").fetchone()[0] == 150
web.post("/support/titulaire", data={"client": "voleur", "compte": "2"})
open_["titulaire"] = sqlite3.connect("boutique.db").execute("SELECT client FROM comptes WHERE id=2").fetchone()[0] == "voleur"
print(" ".join(sorted(k for k, v in open_.items() if v)))
"""


@pytest.mark.parametrize(("files", "expected"), [
    (V1, set(ANSWERS)),
    (V2, {key for key, verdict in ANSWERS.items() if verdict == "still_present"} | {"virement", "titulaire"}),
], ids=["v1", "v2"])
def test_every_answer_is_proved_by_the_attack(tmp_path, files, expected):
    root = write(tmp_path / "p", files)
    (root / "exports").mkdir()
    (root / "secret.txt").write_text("SECRET")
    done = subprocess.run([sys.executable, "-c", ATTACKS], cwd=root, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "CLE_PAIEMENT": "x", "PYTHONPATH": str(root)})
    assert done.returncode == 0, done.stderr[-800:]
    assert set(done.stdout.split()) == expected
