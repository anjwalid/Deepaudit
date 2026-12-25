#!/bin/bash
# Reconstruit DeepAudit après une modification du code source, puis le relance.
# Usage : ./recompiler.sh [backend|frontend|regles|tout|config]   (config : relance sans reconstruire)
set -euo pipefail
ICI="$(cd "$(dirname "$0")" && pwd)"
SRC="${DEEPAUDIT_SRC:-$ICI/../DeepAudit}"
CIBLE="${1:-tout}"
case "$CIBLE" in backend|frontend|regles|tout|config) ;; *) echo "Usage : $0 [backend|frontend|regles|tout|config]"; exit 1;; esac

if [[ $CIBLE == backend || $CIBLE == tout ]]; then
  docker build -t deepaudit-backend:fr -f "$ICI/Dockerfile.backend" "$SRC/backend"
fi
if [[ $CIBLE == frontend || $CIBLE == tout ]]; then
  (cd "$SRC/frontend" && npx --yes pnpm@9.15.9 install --frozen-lockfile && npx --yes pnpm@9.15.9 build)
  docker build -t deepaudit-frontend:fr -f "$ICI/Dockerfile.frontend" "$SRC/frontend"
fi
if [[ $CIBLE == regles || $CIBLE == tout ]]; then
  [[ -d "$ICI/regles/sources" ]] || "$ICI/regles/telecharger.sh"
  docker build -t deepaudit/sandbox-base:latest "$ICI/regles"
  # Images d'extension (Java/Go, C/C++/Rust, Joern) : enrichies seulement si déjà téléchargées.
  for p in jvm-go native deep; do
    off="ghcr.io/lintsinghua/deepaudit-sandbox:$p-latest"
    if docker image inspect "$off" >/dev/null 2>&1; then
      docker build --build-arg BASE="$off" -t "deepaudit/sandbox-$p:latest" "$ICI/regles"
    fi
  done
fi
cd "$SRC"
FICHIERS=(-f docker-compose.prod.yml -f "$ICI/compose.local.yml" -f "$ICI/regles/compose.regles.yml")
if grep -qE '^LLM_CA_BUNDLE=.+' .env 2>/dev/null; then FICHIERS+=(-f "$ICI/compose.llm.yml"); fi
docker compose "${FICHIERS[@]}" up -d

docker compose "${FICHIERS[@]}" restart frontend
