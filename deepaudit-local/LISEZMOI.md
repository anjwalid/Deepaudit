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
