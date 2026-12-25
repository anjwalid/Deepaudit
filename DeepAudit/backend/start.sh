#!/bin/bash
# Démarre le backend avec uv

set -e

echo "🚀 Démarrage du backend DeepAudit..."

# Vérifie que uv est installé
if ! command -v uv &> /dev/null; then
    echo "❌ uv est introuvable, installez-le d'abord :"
    echo "   curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi

# Synchronise les dépendances si nécessaire
if [ ! -d ".venv" ]; then
    echo "📦 Premier lancement, installation des dépendances..."
    uv sync
fi

# Migre la base de données
echo "🔄 Migration de la base de données..."
uv run alembic upgrade head

# Démarre le service
echo "✅ Démarrage du backend..."
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --no-access-log

