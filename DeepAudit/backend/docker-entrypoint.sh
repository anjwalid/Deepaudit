#!/bin/bash
set -e

echo "🚀 Démarrage du backend DeepAudit..."

# Attend que PostgreSQL soit prêt
echo "⏳ Attente de la base de données..."
max_retries=30
retry_count=0

while [ $retry_count -lt $max_retries ]; do
    if .venv/bin/python -c "
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
import os

async def check_db():
    engine = create_async_engine(os.environ.get('DATABASE_URL', ''))
    try:
        async with engine.connect() as conn:
            await conn.execute(text('SELECT 1'))
        return True
    except Exception:
        return False
    finally:
        await engine.dispose()

from sqlalchemy import text
exit(0 if asyncio.run(check_db()) else 1)
" 2>/dev/null; then
        echo "✅ Connexion à la base de données réussie"
        break
    fi

    retry_count=$((retry_count + 1))
    echo "   Nouvel essai $retry_count/$max_retries..."
    sleep 2
done

if [ $retry_count -eq $max_retries ]; then
    echo "❌ Connexion à la base de données impossible, vérifiez DATABASE_URL"
    exit 1
fi

# Migre la base de données
echo "📦 Migration de la base de données..."
.venv/bin/alembic upgrade head

echo "✅ Migration de la base de données terminée"

# Démarre uvicorn
echo "🌐 Démarrage de l'API..."
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
