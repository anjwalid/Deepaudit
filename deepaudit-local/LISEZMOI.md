# DeepAudit en français : installation, règles, recompilation

Garder les dossiers `DeepAudit/` et `deepaudit-local/` côte à côte.

1. Prérequis : Docker + Compose, Git, OpenSSL ; Node.js 20 ou plus pour l'interface.
2. Créer `DeepAudit/.env` (une seule fois, à conserver) :
   `(cd DeepAudit && umask 077 && printf 'SECRET_KEY=%s\nBOOTSTRAP_ADMIN_EMAIL=admin@example.com\nBOOTSTRAP_ADMIN_PASSWORD=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 16)" > .env)`
3. Tout construire et démarrer : `./deepaudit-local/recompiler.sh`

Après une modification :
- `backend/app` : `./deepaudit-local/recompiler.sh backend`
- `frontend/src` : `./deepaudit-local/recompiler.sh frontend`
- règles Semgrep (`regles/perso/<nom>/*.yaml`) : `./deepaudit-local/recompiler.sh regles`

Mettre à jour les règles et la base OSV : `./deepaudit-local/regles/telecharger.sh`, puis `recompiler.sh regles`.

Si une dépendance Python change (`pyproject.toml`), l'image doit être reconstruite avec `backend/Dockerfile`.

## Utiliser un proxy LLM interne (LiteLLM, vLLM, One-API…)

Ajouter dans `DeepAudit/.env` :

    LLM_PROVIDER=openai_compatible
    LLM_BASE_URL=https://litellm.entreprise.local/v1
    LLM_API_KEY=votre-cle-litellm
    LLM_MODEL=nom-du-modele-dans-litellm
    # Seulement si l'adresse est en HTTPS avec un certificat de l'entreprise (Red Hat) :
    LLM_CA_BUNDLE=/etc/pki/tls/certs/ca-bundle.crt

Puis relancer sans reconstruire : `./deepaudit-local/recompiler.sh config`

Les réglages enregistrés dans l'interface passent avant ceux de `.env`.

## Utiliser Claude Code et son abonnement (usage personnel)

1. Sur votre ordinateur : `npm install -g @anthropic-ai/claude-code`, puis `claude setup-token` (abonnement Claude nécessaire).
2. Ajouter dans `DeepAudit/.env` : `CLAUDE_CODE_OAUTH_TOKEN=le-jeton-affiché`. Ce jeton donne accès à votre abonnement : ne le partagez pas.
3. `./deepaudit-local/recompiler.sh backend`
4. Dans l'application, avec le compte administrateur : Paramètres > « Claude Code (abonnement personnel) », modèle `sonnet`, `opus` ou `haiku`, puis « Tester ».

Seuls les administrateurs peuvent le choisir, et `recompiler.sh` refuse de l'associer à `DOMAINE` : pour des clients, il faut une clé API. Commencer par quelques fichiers avec un budget de tokens. Chaque tour renvoie toute la conversation, donc la limite de l'abonnement s'atteint vite. Quand elle est atteinte, l'audit s'arrête et peut être repris plus tard.

## Mettre en ligne (production)

Il faut un serveur Linux dédié (le backend pilote Docker, il a donc de fait les droits root), Docker + Compose, Node.js 20, les ports 80 et 443 ouverts et un nom de domaine dont l'enregistrement DNS pointe vers ce serveur.

1. `./deepaudit-local/saas/creer-env.sh app.exemple.fr admin@exemple.fr`
2. Renseigner `LLM_PROVIDER`, `LLM_API_KEY` et `LLM_MODEL` dans `DeepAudit/.env`.
3. `./deepaudit-local/recompiler.sh`, puis ouvrir `https://app.exemple.fr`.

Dès que `DOMAINE` est renseigné : HTTPS automatique (Caddy), seuls 80 et 443 sont ouverts, quotas par compte, inscription fermée (l'administrateur crée les comptes) et sauvegarde quotidienne dans `deepaudit-local/saas/sauvegardes/`. Copier ce dossier et `.env` hors du serveur : sans `SECRET_KEY`, les clés API enregistrées sont illisibles.

`creer-env.sh` sert à une nouvelle installation. Sur une base existante, changer d'abord le mot de passe dans PostgreSQL, puis `POSTGRES_PASSWORD`.

Restaurer la base, backend arrêté (depuis `DeepAudit/`) :
`docker exec -i <conteneur-db> pg_restore -U postgres -d deepaudit --clean --if-exists < base-DATE.dump`

Les images de base sont figées dans `deepaudit-local/images.lock` : ajouter ce fichier à Git. Pour les mettre à jour : `./deepaudit-local/recompiler.sh maj-images`.
