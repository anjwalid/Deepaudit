#!/bin/sh
# Une sauvegarde au démarrage puis chaque jour : base PostgreSQL et fichiers envoyés.
umask 077
while :; do
  d=$(date +%Y%m%d-%H%M%S)
  base="/sauvegardes/base-$d.dump"
  fichiers="/sauvegardes/fichiers-$d.tar.gz"
  if pg_dump -h db -U postgres -Fc deepaudit > "$base.tmp" && tar -czf "$fichiers.tmp" -C /uploads .; then
    mv "$base.tmp" "$base" && mv "$fichiers.tmp" "$fichiers"
    echo "OK sauvegarde $d"
    find /sauvegardes -type f \( -name 'base-*.dump' -o -name 'fichiers-*.tar.gz' \) -mtime "+${GARDER_JOURS:-14}" -delete
    sleep 86400
  else
    rm -f "$base.tmp" "$fichiers.tmp"
    echo "ERREUR sauvegarde $d, nouvel essai dans 10 minutes" >&2
    sleep 600
  fi
done
