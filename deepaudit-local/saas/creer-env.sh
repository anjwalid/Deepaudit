#!/bin/bash
# Crée DeepAudit/.env pour une NOUVELLE installation publique.
# Usage : ./creer-env.sh app.exemple.fr admin@exemple.fr
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage : $0 domaine email-admin"; exit 1; }
ENV="$(cd "$(dirname "$0")/../../DeepAudit" && pwd)/.env"
[[ ! -e $ENV ]] || { echo "$ENV existe déjà : je n'y touche pas."; exit 1; }
umask 077
alea() { openssl rand -hex "$1"; }
cat > "$ENV" <<FIN
DOMAINE=$1
SECRET_KEY=$(alea 32)
POSTGRES_PASSWORD=$(alea 24)
REDIS_PASSWORD=$(alea 24)
BOOTSTRAP_ADMIN_EMAIL=$2
BOOTSTRAP_ADMIN_PASSWORD=$(alea 16)

# Fournisseur IA payé par vous et partagé par les clients
LLM_PROVIDER=openai
LLM_API_KEY=
LLM_MODEL=

# Limites par compte, 0 = illimité
QUOTA_AUDITS_PER_MONTH=10
QUOTA_INSTANT_PER_MONTH=100
QUOTA_CONCURRENT_AUDITS=1
QUOTA_TOKENS_PER_AUDIT=5000000
QUOTA_FILES_PER_SCAN=300

# À laisser fermé tant que la vérification des e-mails n'existe pas
PUBLIC_REGISTRATION_ENABLED=false
FIN
echo "Créé : $ENV (mot de passe admin : BOOTSTRAP_ADMIN_PASSWORD). Gardez-en une copie en lieu sûr."
