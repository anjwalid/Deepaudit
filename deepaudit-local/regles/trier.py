"""Range les règles Semgrep par langage dans /opt/rules/semgrep.

DeepAudit ne charge que les dossiers portant le nom d'un langage détecté.
Les identifiants déjà présents sont ignorés pour éviter les doublons.
"""
import re
import sys
from collections import Counter
from pathlib import Path

from ruamel.yaml import YAML

ALIAS = {
    "py": "python", "python2": "python", "python3": "python", "js": "javascript",
    "ts": "typescript", "golang": "go", "c++": "cpp", "c#": "csharp", "kt": "kotlin",
    "rb": "ruby", "rs": "rust",
}
LANGAGES = {"python", "javascript", "typescript", "java", "kotlin", "go", "php", "c",
            "cpp", "csharp", "ruby", "rust"}
IGNORES = {"rules-audit", "noisy", "perf-templates", "qa", "spec", "mappings", "ci", ".github"}

# Règle que Semgrep ne sait pas analyser.
INVALIDES = {"UnsafeHttpInvokerServiceExporter-extends"}

source, cible = Path(sys.argv[1]), Path(sys.argv[2])
yaml = YAML(typ="safe")
sortie = YAML()
sortie.width = 100000


def lire(fichier):
    try:
        doc = yaml.load(fichier.read_text(encoding="utf-8"))
    except Exception:
        return []
    regles = doc.get("rules") if isinstance(doc, dict) else None
    return [r for r in regles or [] if isinstance(r, dict) and r.get("id") and r.get("message")
            and r["id"] not in INVALIDES]


connus = {(l.name, r["id"]) for l in cible.iterdir() if l.is_dir()
          for f in l.rglob("*.y*ml") for r in lire(f)}
ajouts, doublons = Counter(), 0
for fichier in sorted(source.rglob("*.y*ml")):
    relatif = fichier.relative_to(source)
    if IGNORES & set(relatif.parts) or re.search(r"\.(test|fixed)\.", fichier.name):
        continue
    par_langage = {}
    for regle in lire(fichier):
        for nom in {ALIAS.get(str(l).lower(), str(l).lower()) for l in regle.get("languages", [])}:
            if nom not in LANGAGES:
                continue
            if (nom, regle["id"]) in connus:
                doublons += 1
                continue
            connus.add((nom, regle["id"]))
            par_langage.setdefault(nom, []).append(regle)
    for nom, regles in par_langage.items():
        dossier = cible / nom / "externes" / relatif.parts[0]
        dossier.mkdir(parents=True, exist_ok=True)
        with open(dossier / ("-".join(relatif.with_suffix("").parts[1:]) + ".yaml"), "w") as f:
            sortie.dump({"rules": regles}, f)
        ajouts[nom] += len(regles)
print("Règles ajoutées :", dict(sorted(ajouts.items())), "total", sum(ajouts.values()), "- doublons ignorés", doublons)
