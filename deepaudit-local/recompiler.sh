#!/bin/bash
# Reconstruit DeepAudit après une modification du code source, puis le relance.
# Usage : ./recompiler.sh [backend|frontend|regles|tout|config|maj-images]
# config : relance sans reconstruire ; maj-images : prend les dernières images de base puis reconstruit tout
set -euo pipefail
ICI="$(cd "$(dirname "$0")" && pwd)"
SRC="${DEEPAUDIT_SRC:-$ICI/../DeepAudit}"
CIBLE="${1:-tout}"
# Les images de base sont figées par empreinte au premier passage (images.lock, à garder dans Git).
VERROU="$ICI/images.lock"
if [[ $CIBLE == maj-images ]]; then rm -f "$VERROU"; CIBLE=tout; fi
base() {
  local nom="ghcr.io/lintsinghua/deepaudit-$1" ref
  ref="$(grep -F "$nom@" "$VERROU" 2>/dev/null | head -1 || true)"
  if [[ -z $ref ]]; then
    docker pull -q "$nom:latest" >&2
    ref="$(docker image inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' "$nom:latest" | grep -F "$nom@" | head -1)"
    echo "$ref" >> "$VERROU"
  fi
  echo "$ref"
}

case "$CIBLE" in backend|frontend|regles|tout|config) ;; *) echo "Usage : $0 [backend|frontend|regles|tout|config|maj-images]"; exit 1;; esac

if [[ $CIBLE == backend || $CIBLE == tout ]]; then
  BASE="$(base backend)"
  docker build --build-arg BASE="$BASE" -t deepaudit-backend:fr -f "$ICI/Dockerfile.backend" "$SRC/backend"
fi
if [[ $CIBLE == frontend || $CIBLE == tout ]]; then
  (cd "$SRC/frontend" && npx --yes pnpm@9.15.9 install --frozen-lockfile && npx --yes pnpm@9.15.9 build)
  BASE="$(base frontend)"
  docker build --build-arg BASE="$BASE" -t deepaudit-frontend:fr -f "$ICI/Dockerfile.frontend" "$SRC/frontend"
fi
if [[ $CIBLE == regles || $CIBLE == tout ]]; then
  [[ -e "$ICI/regles/.complet" ]] || "$ICI/regles/telecharger.sh"
  BASE="$(base sandbox)"
  docker build --build-arg BASE="$BASE" -t deepaudit/sandbox-base:latest "$ICI/regles"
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
if grep -qE '^CLAUDE_CODE_OAUTH_TOKEN=.+' .env 2>/dev/null; then
  if grep -qE '^DOMAINE=.+' .env; then
    echo "Claude Code est réservé à un usage personnel : retirez CLAUDE_CODE_OAUTH_TOKEN ou DOMAINE de .env." >&2
    exit 1
  fi
  if [[ $CIBLE == backend || $CIBLE == tout ]] || ! docker image inspect deepaudit-backend:claude >/dev/null 2>&1; then
    docker build -t deepaudit-backend:claude - < "$ICI/Dockerfile.claude-code"
  fi
  FICHIERS+=(-f "$ICI/compose.claude-code.yml")
fi
if grep -qE '^DOMAINE=.+' .env 2>/dev/null; then
  export SAAS_DIR="$ICI/saas"
  mkdir -p "$SAAS_DIR/sauvegardes"
  FICHIERS+=(-f "$SAAS_DIR/compose.saas.yml")
fi
docker compose "${FICHIERS[@]}" up -d

docker compose "${FICHIERS[@]}" restart frontend
