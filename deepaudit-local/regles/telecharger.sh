#!/bin/bash
# À lancer sur une machine connectée : récupère les règles et la base OSV.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p sources osv perso
rm -f .complet
depot() { rm -rf "sources/$1"; git clone -q --depth 1 "$2" "sources/$1"; rm -rf "sources/$1/.git"; echo "OK $1"; }
depot trailofbits https://github.com/trailofbits/semgrep-rules.git
depot 0xdea https://github.com/0xdea/semgrep-rules.git
depot elttam https://github.com/elttam/semgrep-rules.git
depot gitlab https://gitlab.com/gitlab-org/security-products/sast-rules.git
for eco in ${OSV_ECOSYSTEMES:-PyPI npm Maven Go crates.io Packagist RubyGems}; do
  mkdir -p "osv/osv-scanner/$eco"
  curl -fsS --retry 3 "https://osv-vulnerabilities.storage.googleapis.com/$eco/all.zip" -o "osv/osv-scanner/$eco/all.zip"
  echo "OK OSV $eco"
done
# Témoin lu par recompiler.sh : absent si un téléchargement a échoué.
touch .complet
