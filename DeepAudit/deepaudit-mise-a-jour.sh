#!/usr/bin/env bash
# Met DeepAudit a jour sans toucher a l ancienne base : la nouvelle version travaille sur une copie.
#   A lancer dans le dossier de la NOUVELLE version (celui qui contient docker-compose.yml) :
#   sudo bash deepaudit-mise-a-jour.sh                        (cherche seul le proxy de la machine)
#   sudo bash deepaudit-mise-a-jour.sh http://ADRESSE:PORT    (si le proxy n est pas trouve)
set -euo pipefail
NOUVEAU=deepaudit_nouveau
fin() { echo; echo "ARRET : $1"; echo "L ancienne version n a pas ete touchee."; exit 1; }
etiquette() { docker inspect -f "{{index .Config.Labels \"com.docker.compose.$2\"}}" "$1"; }
volume() { docker inspect -f "{{range .Mounts}}{{if and (eq .Type \"volume\") (eq .Destination \"$2\")}}{{.Name}}{{end}}{{end}}" "$1"; }
# Pas de reglages de developpement : adminer ouvrirait la base au reseau.
compose() { docker compose -p "$NOUVEAU" -f docker-compose.yml "$@"; }

echo "== 1/6 Recherche de l ancienne version"
[ -f docker-compose.yml ] && [ -f backend/alembic/versions/016_add_project_language_report.py ] || fin "lance ce script dans le dossier de la nouvelle version."
DB=
for id in $(docker ps -q --filter label=com.docker.compose.service=db); do
  if docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$id" | grep -x 'POSTGRES_DB=deepaudit' >/dev/null; then
    [ -z "$DB" ] || fin "deux bases DeepAudit tournent. Montre-moi : docker ps"
    DB=$id
  fi
done
[ -n "$DB" ] || fin "aucune base DeepAudit ne tourne. Demarre l ancienne version d abord."
ANCIEN=$(etiquette "$DB" project); DOSSIER=$(etiquette "$DB" project.working_dir)
[ "$ANCIEN" != "$NOUVEAU" ] || fin "la nouvelle version tourne deja."
[ "$(realpath "$DOSSIER" 2>/dev/null)" != "$(realpath .)" ] || fin "decompresse la nouvelle version dans un AUTRE dossier que l ancienne."
API=$(docker ps -q --filter "label=com.docker.compose.project=$ANCIEN" --filter label=com.docker.compose.service=backend | head -1)
[ -n "$API" ] || fin "le backend de l ancienne version ne tourne pas."
VOL_DB=$(volume "$DB" /var/lib/postgresql/data); VOL_ZIP=$(volume "$API" /app/uploads)
[ -n "$VOL_DB" ] || fin "la base n est pas dans un volume Docker."
IMAGE_DB=$(docker inspect -f '{{.Config.Image}}' "$DB")
docker exec "$DB" cat /var/lib/postgresql/data/PG_VERSION | grep -x 15 >/dev/null || fin "l ancienne base n est pas en PostgreSQL 15 : il faut une autre methode."
for v in postgres_data backend_uploads; do
  if docker volume inspect "${NOUVEAU}_$v" >/dev/null 2>&1; then fin "le volume ${NOUVEAU}_$v existe deja. Montre-moi : docker volume ls"; fi
done
echo "Ancienne version : $ANCIEN, dans $DOSSIER"

compte() { docker exec "$1" psql -U postgres -d deepaudit -Atc "select 'projets '||(select count(*) from projects)||', comptes '||(select count(*) from users)||', audits '||(select count(*) from audit_tasks)"; }
AVANT=$(compte "$DB"); echo "Contenu actuel : $AVANT"

echo "== 2/6 Sauvegarde"
SAUVE="$PWD/sauvegarde-$(date +%Y%m%d-%H%M%S)"; mkdir -m 700 "$SAUVE"
docker exec "$DB" pg_dump -U postgres -Fc deepaudit > "$SAUVE/base.dump"
docker exec -i "$DB" pg_restore -l < "$SAUVE/base.dump" | grep 'TABLE DATA public projects' >/dev/null || fin "la sauvegarde de la base est incomplete."
docker cp "$API:/app/uploads" "$SAUVE/uploads" >/dev/null 2>&1 || echo "(aucun fichier de projet a sauvegarder)"
echo "Sauvegarde : $SAUVE"

echo "== 3/6 Reglages"
umask 077
[ -f .env ] || { [ -f "$DOSSIER/.env" ] && cp "$DOSSIER/.env" .env; } || true
[ -f backend/.env ] || { [ -f "$DOSSIER/backend/.env" ] && cp "$DOSSIER/backend/.env" backend/.env; } || touch backend/.env
touch .env
valeur() { docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$2" | sed -n "s/^$1=//p" | tail -1; }
ecrire() { local f=${3:-backend/.env}; { grep -v "^$1=" "$f" || true; printf '%s=%s\n' "$1" "$2"; } > "$f.tmp"; mv "$f.tmp" "$f"; }
# Une base deja creee garde son mot de passe.
ecrire POSTGRES_PASSWORD "$(valeur POSTGRES_PASSWORD "$DB")" .env
CLE=$(valeur SECRET_KEY "$API"); CLES=$(valeur ENCRYPTION_KEYS "$API")
CLE=${CLE:-changethis_in_production_to_a_long_random_string}
case "$CLE" in changethis_in_production_to_a_long_random_string|your-super-secret-key-change-this-in-production|your-random-secret-key-at-least-32-characters) FAIBLE=1;; *) FAIBLE=;; esac
if [ -n "$FAIBLE" ] || [ "${#CLE}" -lt 32 ]; then
  # La nouvelle version refuse une cle faible. L ancienne reste dans la liste pour relire les cles IA deja enregistrees.
  NEUVE=$(openssl rand -hex 32)
  ecrire SECRET_KEY "$NEUVE"; ecrire ENCRYPTION_KEYS "$NEUVE,${CLES:+$CLES,}$CLE"
  echo "Cle de securite trop faible : remplacee. Il faudra se reconnecter."
else
  ecrire SECRET_KEY "$CLE"; [ -z "$CLES" ] || ecrire ENCRYPTION_KEYS "$CLES"
fi

echo "Certificats du reseau"
CONTEXTES=(backend frontend docker/sandbox)
propre() { sed -E 's#//[^/@ ]*@#//***@#g'; }
# Lance une commande par le proxy choisi, ou en direct s il est vide. L adresse n apparait pas dans la liste des programmes.
PROXY=
par_proxy() { (if [ -n "$PROXY" ]; then export http_proxy="$PROXY" https_proxy="$PROXY" HTTPS_PROXY="$PROXY"; else unset http_proxy https_proxy HTTPS_PROXY all_proxy ALL_PROXY; fi; unset no_proxy NO_PROXY; "$@"); }
# Un fichier par certificat : c est ce que demande update-ca-certificates.
ranger() {
  local f d; rm -rf "$1"; mkdir "$1"
  for f in "${@:2}"; do
    [ -f "$f" ] || continue
    if grep -a 'BEGIN CERTIFICATE' "$f" >/dev/null; then cat "$f"; else openssl x509 -inform DER -in "$f" 2>/dev/null || true; fi; echo
  done | tr -d '\r' | awk -v d="$1" '/BEGIN CERTIFICATE/{n++; on=1} on{print > (d "/entreprise-" n ".crt")} /END CERTIFICATE/{on=0}'
}
TRAVAIL=$(mktemp -d)
ranger "$TRAVAIL/choisi" certificat-entreprise.crt /etc/pki/ca-trust/source/anchors/* /usr/share/pki/ca-trust-source/anchors/* /usr/local/share/ca-certificates/*.crt
# Ce que la machine accepte deja, plus ce qu on vient de trouver.
MACHINE=; for f in /etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem /etc/ssl/certs/ca-certificates.crt; do [ -z "$MACHINE" ] && [ -f "$f" ] && MACHINE=$f; done
cat ${MACHINE:+"$MACHINE"} "$TRAVAIL"/choisi/*.crt > "$TRAVAIL/tous.pem" 2>/dev/null || true

URLS=(
  http://deb.debian.org/debian/dists/bookworm/InRelease
  https://pypi.org/simple/pip/
  "$(grep -m1 -oE 'https://files.pythonhosted.org/[^"]+' backend/uv.lock)"
  https://registry.npmjs.org/pnpm/-/pnpm-9.15.9.tgz
  https://github.com/gitleaks/gitleaks/releases/download/v8.18.2/gitleaks_8.18.2_linux_x64.tar.gz
  "https://github.com/semgrep/semgrep-rules.git/info/refs?service=git-upload-pack"
)
# Une ligne par site : etat, site, code. On ne lit que le debut des fichiers.
sonder() {
  local u lu c code site
  for u in "${URLS[@]}"; do
    c=0; lu=$(par_proxy curl -sL -r 0-0 -o /dev/null --max-time 20 --cacert "$TRAVAIL/tous.pem" -w '%{http_code} %{url_effective}' "$u" 2>/dev/null) || c=$?
    code=${lu%% *}; site=$(printf '%s' "${lu#* }" | cut -d/ -f3)
    if [ "$c" = 60 ]; then echo "CERTIFICAT $site $code"; continue; fi
    # Un proxy qui refuse un site HTTPS coupe la connexion : curl repond 56 (ou 97), sans code.
    if [ -n "$PROXY" ] && { [ "$c" = 56 ] || [ "$c" = 97 ]; }; then echo "INTERDIT $site $code"; continue; fi
    case "$code" in 2*) echo "ok $site $code";; 403|407|451) echo "INTERDIT $site $code";; *) echo "? $site $code";; esac
  done
}
PROXYS=("" "${1:-}" "${https_proxy:-}" "${http_proxy:-}" "$(docker info --format '{{.HTTPSProxy}}' 2>/dev/null || true)" "$(docker info --format '{{.HTTPProxy}}' 2>/dev/null || true)")
while read -r ligne; do PROXYS+=("$ligne"); done < <(grep -hiE '^ *(export +)?(https?_proxy|proxy) *=' /etc/environment /etc/profile.d/*.sh /etc/dnf/dnf.conf /etc/yum.conf 2>/dev/null | sed -E 's/^[^=]*= *//; s/["'"'"']//g')
MIEUX=; CHOIX=; NOTE=999; DEJA="|"
for p in "${PROXYS[@]}"; do
  case "$p" in ""|http*) ;; *) p="http://$p";; esac
  # Docker masque le mot de passe d un proxy par xxxxx : cette adresse ne marcherait pas.
  case "$p" in *xxxxx*) continue;; esac
  case "$DEJA" in *"|$p|"*) continue;; esac; DEJA="$DEJA$p|"
  PROXY=$p; vu=$(sonder)
  echo "Sites necessaires, ${p:-en direct}" | propre; echo "$vu" | sed 's/^/  /'
  n=$(echo "$vu" | awk '$1=="INTERDIT"{n+=10} $1=="CERTIFICAT"{n+=10} $1=="?"{n+=1} END{print n+0}')
  if [ "$n" -lt "$NOTE" ]; then NOTE=$n; MIEUX=$vu; CHOIX=$p; fi
  [ "$n" != 0 ] || break
done
PROXY=$CHOIX
REFUS=$(echo "$MIEUX" | awk '$1=="CERTIFICAT"{print $2; exit}')
if [ -n "$REFUS" ]; then
  echo "Certificat refuse pour : $REFUS"
  fin "il manque le certificat racine de l entreprise. Demande-le a l equipe reseau (fichier .crt ou .cer), mets-le ici sous le nom certificat-entreprise.crt, puis relance."
fi
INTERDITS=$(echo "$MIEUX" | awk '$1=="INTERDIT"{printf " %s", $2}')
[ -z "$INTERDITS" ] || fin "le reseau interdit :$INTERDITS. Si l entreprise a un proxy : sudo bash $0 http://ADRESSE:PORT. Sinon, demande a l equipe reseau d autoriser ces sites pour ce serveur."
echo "Chemin choisi : ${PROXY:-direct}" | propre
# La machine connait le certificat, mais pas dans un dossier habituel : on donne tout ce qu elle accepte.
ls "$TRAVAIL"/choisi/*.crt >/dev/null 2>&1 || ranger "$TRAVAIL/choisi" ${MACHINE:+"$MACHINE"}
for c in "${CONTEXTES[@]}"; do rm -f "$c"/certs/*.crt; cp "$TRAVAIL"/choisi/*.crt "$c/certs/" 2>/dev/null || true; chmod -R a+rX "$c/certs"; done
echo "Certificats donnes a la construction : $(find "$TRAVAIL/choisi" -name '*.crt' | wc -l)"
rm -rf "$TRAVAIL"

echo "== 4/6 Construction (long). L ancienne version tourne toujours."
ARGS=(); [ -z "$PROXY" ] || for n in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy; do ARGS+=(--build-arg "$n=$PROXY"); done
compose build ${ARGS[@]+"${ARGS[@]}"} || fin "la construction a echoue. Montre-moi les dernieres lignes."
[ "$(getenforce 2>/dev/null || true)" != Enforcing ] || chcon -t container_file_t frontend/nginx.conf || true

# La nouvelle version desactive les comptes qui ont encore le mot de passe de demonstration, et leurs projets avec.
# On garde le compte, avec un nouveau mot de passe.
python_neuf() { docker run --rm -i --network none -e SECRET_KEY="$(openssl rand -hex 32)" "${NOUVEAU}-backend" .venv/bin/python -c "$1"; }
FAIBLES=$(docker exec "$DB" psql -U postgres -d deepaudit -At -F ' ' -c "select id, email, hashed_password from users where email = 'demo@example.com' or role = 'admin' or is_superuser" | python_neuf '
import sys
from app.core.security import verify_password
from app.db.init_db import LEGACY_DEMO_PASSWORD
for line in sys.stdin:
    ident, email, hashed = line.split()
    if verify_password(LEGACY_DEMO_PASSWORD, hashed):
        print(ident, email)
') || fin "la verification des comptes a echoue."
EMPREINTE=
if [ -n "$FAIBLES" ]; then
  echo "Ces comptes ont encore le mot de passe de demonstration :"; echo "$FAIBLES" | cut -d' ' -f2
  while :; do
    read -rsp "Nouveau mot de passe (12 caracteres ou plus, rien ne s affiche) : " MDP < /dev/tty; echo
    read -rsp "Encore une fois : " MDP2 < /dev/tty; echo
    [ "$MDP" = "$MDP2" ] && [ "${#MDP}" -ge 12 ] && [ "${#MDP}" -le 60 ] && break
    echo "Trop court, trop long, ou different. Recommence."
  done
  EMPREINTE=$(printf '%s' "$MDP" | python_neuf 'import sys; from app.core.security import get_password_hash; print(get_password_hash(sys.stdin.read()))') || fin "le nouveau mot de passe n a pas pu etre prepare."
  unset MDP MDP2
fi

echo "== 5/6 Copie des donnees"
mapfile -t TOUS < <(docker ps -q --filter "label=com.docker.compose.project=$ANCIEN")
retour() {
  trap - EXIT INT TERM; set +e
  echo; echo "PROBLEME : je remets l ancienne version."
  compose logs --tail 40 backend 2>/dev/null || true
  compose down >/dev/null 2>&1 || true
  # Seulement les copies faites par ce script.
  docker volume rm "${NOUVEAU}_postgres_data" "${NOUVEAU}_backend_uploads" >/dev/null 2>&1 || true
  docker start "${TOUS[@]}" >/dev/null && echo "L ancienne version tourne de nouveau, avec ses donnees."
  exit 1
}
trap retour EXIT
trap 'exit 1' INT TERM
docker stop "${TOUS[@]}" >/dev/null
copier() { docker volume create "$2" >/dev/null; docker run --rm -v "$1:/avant:ro" -v "$2:/apres" --entrypoint sh "$IMAGE_DB" -c 'cp -a /avant/. /apres/'; }
copier "$VOL_DB" "${NOUVEAU}_postgres_data"
[ -z "$VOL_ZIP" ] || copier "$VOL_ZIP" "${NOUVEAU}_backend_uploads"

echo "== 6/6 Demarrage de la nouvelle version"
if [ -n "$EMPREINTE" ]; then
  compose up -d --no-build db
  NEUVE_DB=$(compose ps -q db)
  for _ in $(seq 30); do if docker exec "$NEUVE_DB" pg_isready -U postgres >/dev/null; then break; fi; sleep 2; done
  while read -r ident _; do
    echo "update users set hashed_password = :'empreinte' where id = :'ident';" | docker exec -i "$NEUVE_DB" psql -q -v ON_ERROR_STOP=1 -v empreinte="$EMPREINTE" -v ident="$ident" -U postgres -d deepaudit
  done <<< "$FAIBLES"
fi
compose up -d --no-build
PRET=
for _ in $(seq 60); do if curl -sf --noproxy localhost http://localhost:8000/health >/dev/null; then PRET=1; break; fi; sleep 5; done
[ -n "$PRET" ] || exit 1
APRES=$(compte "$(compose ps -q db)")
echo "Avant : $AVANT"; echo "Apres : $APRES"
[ "$AVANT" = "$APRES" ] || exit 1
trap - EXIT INT TERM
echo
echo "DEEPAUDIT EST A JOUR : port 3000. Tes donnees sont la."
echo "L ancienne version est arretee, pas supprimee. Sauvegarde : $SAUVE"
echo "Pour revenir en arriere :"
echo "  sudo docker compose -p $NOUVEAU -f docker-compose.yml stop && sudo docker start ${TOUS[*]}"
