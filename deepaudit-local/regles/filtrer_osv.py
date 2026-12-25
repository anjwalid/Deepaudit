"""Retire les fiches de paquets malveillants (MAL-*) des bases OSV.

Elles font dépasser la limite de 1 Go du bac à sable (npm surtout).
Les vulnérabilités (GHSA, PYSEC, GO, RUSTSEC, etc.) sont toutes conservées.
"""
import sys
import zipfile
from pathlib import Path

source, cible = Path(sys.argv[1]), Path(sys.argv[2])
for archive in sorted(source.rglob("all.zip")):
    sortie = cible / archive.relative_to(source)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as entree, zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as zf:
        noms = [n for n in entree.namelist() if not n.startswith("MAL-")]
        for nom in noms:
            zf.writestr(nom, entree.read(nom))
    print("OSV", archive.parent.name, len(noms), "fiches")
