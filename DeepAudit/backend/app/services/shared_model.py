"""Le modèle d'IA commun. Les administrateurs le choisissent ; tous les audits l'utilisent."""

import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.encryption import (
    SENSITIVE_LLM_FIELDS,
    SENSITIVE_OTHER_FIELDS,
    decrypt_config,
    encrypt_config,
)
from app.core.permissions import is_system_admin
from app.models.administration import SharedModel
from app.models.user import User
from app.models.user_config import UserConfig
from app.services.llm.service import LLMService
from app.services.llm.types import LLMProvider

KEYLESS = frozenset({LLMProvider.OLLAMA, LLMProvider.CLAUDE_CODE})
NEEDS_ADDRESS = frozenset({LLMProvider.OPENAI_COMPATIBLE, LLMProvider.AZURE})

NOT_CONFIGURED = "Aucun modèle d'IA n'est configuré. Contactez un administrateur."
KEY_LOST = "La clé du modèle d'IA ne peut plus être lue. Un administrateur doit la saisir à nouveau."
ADMIN_ONLY = "Le modèle choisi, Claude Code, est un abonnement personnel : seul un administrateur peut lancer un audit."
_ENCRYPTED_PREFIX = "gAAAAA"
FIELDS = (
    "llmProvider", "llmApiKey", "llmModel", "llmBaseUrl", "llmCustomHeaders", "llmVerifyTls", "llmReasoningEffort",
    "llmTemperature", "llmTopP", "llmMaxTokens", "llmTimeout", "llmFirstTokenTimeout", "llmStreamTimeout",
    "agentTimeout", "subAgentTimeout", "toolTimeout",
)


class ModelUnavailable(HTTPException):
    """L'audit ne peut pas partir : aucun modèle utilisable n'est enregistré."""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=409, detail=detail)


def _loads(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def parse(raw: str | None) -> dict[str, Any]:
    """Lire des réglages enregistrés, y compris l'ancien format avec une clé par fournisseur."""
    saved = decrypt_config(_loads(raw), SENSITIVE_LLM_FIELDS)
    if not saved.get("llmProvider"):
        return {}
    try:
        provider = LLMService._parse_provider(saved["llmProvider"])
    except ValueError:
        return {}
    config = {field: saved[field] for field in FIELDS if field in saved}
    config["llmProvider"] = provider.value
    config["llmApiKey"] = saved.get("llmApiKey") or saved.get(f"{provider.value}ApiKey") or None
    if provider == LLMProvider.OLLAMA:
        config["llmBaseUrl"] = saved.get("llmBaseUrl") or saved.get("ollamaBaseUrl") or None
    return config


async def read(db: AsyncSession) -> tuple[dict[str, Any], bool]:
    """Les réglages enregistrés, et si une clé est devenue illisible (`SECRET_KEY` changée)."""
    row = await db.get(SharedModel, 1)
    config = parse(row.config) if row else {}
    # Une clé encore chiffrée après lecture a été écrite avec une autre clé de serveur.
    lost = [field for field in ("llmApiKey", "llmCustomHeaders") if str(config.get(field) or "").startswith(_ENCRYPTED_PREFIX)]
    for field in lost:
        config.pop(field)
    return config, bool(lost)


async def write(db: AsyncSession, config: dict[str, Any], author: str) -> None:
    """Remplacer le modèle commun. L'appelant valide la transaction."""
    row = await db.get(SharedModel, 1, with_for_update=True)
    if row is None:
        row = SharedModel(id=1)
        db.add(row)
    row.config = json.dumps(encrypt_config(config, SENSITIVE_LLM_FIELDS))
    row.updated_by = author


def is_usable(config: dict[str, Any]) -> bool:
    """Vrai si le fournisseur, l'adresse et la clé nécessaires sont là, à l'écran ou dans .env."""
    try:
        resolved = LLMService({"llmConfig": config}).config
    except ValueError:
        return False
    provider = resolved.provider
    if provider in NEEDS_ADDRESS and not resolved.base_url:
        return False
    return provider in KEYLESS or bool(resolved.api_key)


async def require(db: AsyncSession, user_id: str | None) -> dict[str, Any]:
    """Le modèle prêt à servir, ou une erreur claire pour la personne qui lance un audit."""
    config, key_lost = await read(db)
    if not is_usable(config):
        raise ModelUnavailable(KEY_LOST if key_lost else NOT_CONFIGURED)
    provider = LLMService({"llmConfig": config}).config.provider
    if provider == LLMProvider.CLAUDE_CODE:
        # L'abonnement relié au serveur est personnel : il ne sert pas aux autres comptes.
        user = await db.get(User, user_id) if user_id else None
        if not settings.CLAUDE_CODE_ENABLED or user is None or not is_system_admin(user):
            raise ModelUnavailable(ADMIN_ONLY)
    return config


async def personal_settings(db: AsyncSession, user_id: str | None) -> dict[str, Any]:
    """Les réglages propres à la personne : accès Git, langue, analyse fichier par fichier."""
    saved = await db.scalar(select(UserConfig.other_config).where(UserConfig.user_id == user_id)) if user_id else None
    return decrypt_config(_loads(saved), SENSITIVE_OTHER_FIELDS)


async def user_bundle(db: AsyncSession, user_id: str | None) -> dict[str, Any]:
    """Ce dont un audit a besoin : le modèle commun, et les accès Git de la personne."""
    return {"llmConfig": await require(db, user_id), "otherConfig": await personal_settings(db, user_id)}


def display_name(config: dict[str, Any]) -> str:
    return LLMService({"llmConfig": config}).config.model


def with_model(previous: str | None, model: str) -> str:
    """Le nom gardé sur l'audit. Une reprise avec un autre modèle garde les deux."""
    names = [name for name in (previous or "").split(", ") if name]
    return ", ".join([*names, model] if model not in names else names)[:255]

