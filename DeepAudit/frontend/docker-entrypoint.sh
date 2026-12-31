#!/bin/sh
set -e

# Sans jq : l'image se construit sans rien télécharger d'Alpine.
url=$(printf '%s' "${VITE_API_BASE_URL:-/api/v1}" | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g')
printf '{"apiBaseUrl":"%s"}\n' "$url" > "${CONFIG_FILE:-/usr/share/nginx/html/runtime-config.json}"

exec "$@"
