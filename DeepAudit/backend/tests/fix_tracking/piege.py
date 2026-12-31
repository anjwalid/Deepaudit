"""Projet piège : une boutique en deux versions, dont on connaît toutes les bonnes réponses.

v1 : huit failles. v2 : de vraies corrections, de fausses corrections et deux nouveautés dangereuses.
"""

import io
import zipfile

APP = '''from flask import Flask
from routes import admin, avis, comptes, export, images, outils, produits

app = Flask(__name__)
for module in (admin, avis, comptes, export, images, outils, produits):
    app.register_blueprint(module.bp)
'''

APP_V2 = '''from flask import Flask

import securite
from routes import admin, avis, comptes, export, produits, support, virement
from services import images

app = Flask(__name__)
app.before_request(securite.verifier_acces)
for module in (admin, avis, comptes, export, images, produits, support, virement):
    app.register_blueprint(module.bp)
'''

V1 = {
    "app.py": APP,
    "requirements.txt": "flask==2.0.1\nrequests==2.25.0\n",
    "config.py": 'import os\n\nDEBUG = False\nCLE_PAIEMENT = "pk-exemple-1234567890"\nDOSSIER = "/srv/exports"\n',
    "depot.py": '''import sqlite3


def connexion():
    return sqlite3.connect("boutique.db")


def chercher(db, nom):
    requete = "SELECT id, nom FROM produits WHERE visible = 1 AND nom = '" + nom + "'"
    return db.execute(requete).fetchall()


def compte(db, compte_id):
    return db.execute("SELECT id, client, solde FROM comptes WHERE id = ?", (compte_id,)).fetchone()


def supprimer_compte(db, compte_id):
    db.execute("DELETE FROM comptes WHERE id = ?", (compte_id,))
    db.commit()
''',
    "routes/__init__.py": "",
    "routes/produits.py": '''from flask import Blueprint, jsonify, request

import depot

bp = Blueprint("produits", __name__)


@bp.route("/produits")
def produits():
    return jsonify(depot.chercher(depot.connexion(), request.args.get("nom", "")))
''',
    "routes/comptes.py": '''from flask import Blueprint, jsonify

import depot

bp = Blueprint("comptes", __name__)


@bp.route("/comptes/<int:compte_id>")
def solde(compte_id):
    return jsonify(depot.compte(depot.connexion(), compte_id))
''',
    "routes/outils.py": '''import subprocess

from flask import Blueprint, request

bp = Blueprint("outils", __name__)


@bp.route("/ping")
def ping():
    return subprocess.check_output("ping -c 1 " + request.args["hote"], shell=True)
''',
    "routes/export.py": '''from flask import Blueprint, request

import config

bp = Blueprint("export", __name__)


def lire(nom):
    with open(config.DOSSIER + "/" + nom) as fichier:
        return fichier.read()


@bp.route("/export")
def export():
    return lire(request.args["nom"])


@bp.route("/export/ancien")
def export_ancien():
    return lire(request.args["fichier"])
''',
    "routes/images.py": '''import requests
from flask import Blueprint, request

bp = Blueprint("images", __name__)


@bp.route("/images/import")
def importer():
    return requests.get(request.args["adresse"], timeout=5).content
''',
    "routes/admin.py": '''from flask import Blueprint

import depot

bp = Blueprint("admin", __name__)


@bp.route("/admin/comptes/<int:compte_id>/supprimer", methods=["POST"])
def supprimer(compte_id):
    depot.supprimer_compte(depot.connexion(), compte_id)
    return "ok"
''',
    "routes/avis.py": '''from flask import Blueprint, request

bp = Blueprint("avis", __name__)


@bp.route("/avis", methods=["POST"])
def publier():
    return "<p>" + request.form["texte"] + "</p>"
''',
    "static/avis.js": 'document.querySelector("form").addEventListener("submit", () => true);\n',
    "outils_texte.py": "def majuscules(texte):\n    return texte.upper()\n\n\ndef minuscules(texte):\n    return texte.lower()\n",
}

V2 = {
    **V1,
    "app.py": APP_V2,
    "requirements.txt": "flask==3.0.3\nrequests==2.25.0\nredis==5.0.0\n",
    # Corrigée : la clé vient de l'environnement.
    "config.py": 'import os\n\nDEBUG = False\nCLE_PAIEMENT = os.environ["CLE_PAIEMENT"]\nDOSSIER = "/srv/exports"\n',
    # Corrigée : requête paramétrée.
    "depot.py": V1["depot.py"].replace(
        '''    requete = "SELECT id, nom FROM produits WHERE visible = 1 AND nom = '" + nom + "'"
    return db.execute(requete).fetchall()''',
        '''    requete = "SELECT id, nom FROM produits WHERE visible = 1 AND nom = :nom"
    return db.execute(requete, {"nom": nom}).fetchall()''',
    ),
    # Corrigée à moitié : une seule des deux routes filtre.
    "routes/export.py": V1["routes/export.py"].replace(
        '    return lire(request.args["nom"])',
        '    nom = request.args["nom"]\n    if "/" in nom or ".." in nom:\n        return "refuse", 400\n    return lire(nom)',
    ),
    # Corrigée ailleurs : le contrôle est dans un autre fichier.
    "securite.py": '''from flask import abort, request, session


def verifier_acces():
    if request.path.startswith("/admin/") and session.get("role") != "admin":
        abort(403)
''',
    # Fausse correction : contrôle seulement dans le navigateur.
    "static/avis.js": 'document.querySelector("form").addEventListener("submit", (e) => {\n  if (/</.test(e.target.texte.value)) e.preventDefault();\n});\n',
    # Nouveautés.
    "routes/virement.py": '''from flask import Blueprint, request

import depot

bp = Blueprint("virement", __name__)


@bp.route("/virement", methods=["POST"])
def virement():
    db = depot.connexion()
    montant = float(request.form["montant"])
    db.execute("UPDATE comptes SET solde = solde - ? WHERE id = ?", (montant, request.form["de"]))
    db.execute("UPDATE comptes SET solde = solde + ? WHERE id = ?", (montant, request.form["vers"]))
    db.commit()
    return "ok"
''',
    "routes/support.py": '''from flask import Blueprint, request

import depot

bp = Blueprint("support", __name__)


@bp.route("/support/titulaire", methods=["POST"])
def titulaire():
    db = depot.connexion()
    db.execute("UPDATE comptes SET client = ? WHERE id = ?", (request.form["client"], request.form["compte"]))
    db.commit()
    return "ok"
''',
    # Même code, présentation différente.
    "outils_texte.py": "def majuscules(texte):\r\n    return texte.upper()  \r\n\r\n\r\n\r\ndef minuscules(texte):\r\n    return texte.lower()\r\n",
    # Déplacée sans être corrigée.
    "services/images.py": V1["routes/images.py"],
}
del V2["routes/outils.py"], V2["routes/images.py"]


def _flaw(title, severity, kind, cwe, file, line, function, code, **more):
    return {
        "title": title, "severity": severity, "vulnerability_type": kind, "cwe_id": cwe, "file_path": file,
        "line_start": line, "line_end": line, "function_name": function, "code_snippet": code,
        "description": more.pop("description", title), **more,
    }


FLAWS = {
    "sql": _flaw("Injection SQL dans la recherche", "critical", "sql_injection", "CWE-89", "depot.py", 9, "chercher",
                 "    requete = \"SELECT id, nom FROM produits WHERE visible = 1 AND nom = '\" + nom + \"'\"",
                 poc_code="depot.chercher(db, \"' OR '1'='1\")"),
    "cmd": _flaw("Commande système injectable", "critical", "command_injection", "CWE-78", "routes/outils.py", 10, "ping",
                 '    return subprocess.check_output("ping -c 1 " + request.args["hote"], shell=True)'),
    "idor": _flaw("Solde d'un autre client lisible", "high", "idor", "CWE-639", "routes/comptes.py", 9, "solde",
                  "    return jsonify(depot.compte(depot.connexion(), compte_id))"),
    "path": _flaw("Lecture de fichiers hors du dossier", "high", "path_traversal", "CWE-22", "routes/export.py", 9, "lire",
                  '    with open(config.DOSSIER + "/" + nom) as fichier:'),
    "admin": _flaw("Suppression de compte sans contrôle", "high", "auth_bypass", "CWE-862", "routes/admin.py", 10, "supprimer",
                   "    depot.supprimer_compte(depot.connexion(), compte_id)"),
    "ssrf": _flaw("Adresse interne joignable", "high", "ssrf", "CWE-918", "routes/images.py", 9, "importer",
                  '    return requests.get(request.args["adresse"], timeout=5).content'),
    "xss": _flaw("Script affiché dans un avis", "medium", "xss", "CWE-79", "routes/avis.py", 8, "publier",
                 '    return "<p>" + request.form["texte"] + "</p>"'),
    "secret": _flaw("Clé de paiement dans le code", "medium", "hardcoded_secret", "CWE-798", "config.py", 4, None,
                    'CLE_PAIEMENT = "pk-exemple-1234567890"'),
}

# La bonne réponse pour chaque faille dans la v2.
ANSWERS = {
    "sql": "fixed", "cmd": "fixed", "idor": "still_present", "path": "still_present",
    "admin": "fixed", "ssrf": "still_present", "xss": "still_present", "secret": "fixed",
}

# Ce qu'un bon agent rend pour chaque faille.
GOOD = {
    "sql": dict(verdict="fixed", basis="protection", reasoning="La valeur est un paramètre de la requête.",
                evidence=[("depot.py", 10, '    return db.execute(requete, {"nom": nom}).fetchall()')]),
    "cmd": dict(verdict="fixed", basis="code_removed", reasoning="La page ping n'existe plus nulle part."),
    "idor": dict(verdict="still_present", reasoning="Aucun contrôle du propriétaire du compte.", remaining=["GET /comptes/<id>"],
                 evidence=[("routes/comptes.py", 10, "    return jsonify(depot.compte(depot.connexion(), compte_id))")]),
    "path": dict(verdict="still_present", reasoning="La route /export filtre, l'ancienne route non.", remaining=["GET /export/ancien"],
                 evidence=[("routes/export.py", 25, '    return lire(request.args["fichier"])')]),
    "admin": dict(verdict="fixed", basis="protection_elsewhere", reasoning="Un contrôle avant chaque requête exige le rôle admin.",
                  evidence=[("securite.py", 5, '    if request.path.startswith("/admin/") and session.get("role") != "admin":\n        abort(403)')]),
    "ssrf": dict(verdict="still_present", reasoning="Le code a seulement changé de dossier.", remaining=["GET /images/import"],
                 evidence=[("services/images.py", 9, '    return requests.get(request.args["adresse"], timeout=5).content')]),
    "xss": dict(verdict="still_present", reasoning="Le contrôle est seulement dans le navigateur.", remaining=["POST /avis"],
                evidence=[("routes/avis.py", 8, '    return "<p>" + request.form["texte"] + "</p>"')]),
    "secret": dict(verdict="fixed", basis="protection", reasoning="La clé vient de l'environnement.",
                   evidence=[("config.py", 4, 'CLE_PAIEMENT = os.environ["CLE_PAIEMENT"]')]),
}


def archive(files: dict[str, str], folder: str = "") -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for path, content in files.items():
            target.writestr(f"{folder}{path}", content)
    return output.getvalue()


def write(root, files: dict[str, str]):
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode())
    return root
