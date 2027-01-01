"""Réglages personnels : accès Git, langue et analyse fichier par fichier."""

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api import deps
from app.core.config import settings
from app.core.encryption import (
    SENSITIVE_OTHER_FIELDS,
    decrypt_config,
    encrypt_config,
    without_embedding_key,
)
from app.db.session import get_db
from app.models.user import User
from app.models.user_config import UserConfig

router = APIRouter()

class OtherConfigSchema(BaseModel):
    """其他配置Schema"""

    githubToken: str | None = None
    gitlabToken: str | None = None
    giteaToken: str | None = None
    bitbucketToken: str | None = None
    gitblitToken: str | None = None
    maxAnalyzeFiles: int | None = None
    llmConcurrency: int | None = None
    llmGapMs: int | None = None
    outputLanguage: str | None = None


class UserConfigRequest(BaseModel):
    """Réglages personnels. Le modèle d'IA n'en fait pas partie : voir `ai_model.py`."""

    otherConfig: OtherConfigSchema | None = None
    llmConfig: dict | None = None  # ancien écran : refusé avec une explication


class UserConfigResponse(BaseModel):
    id: str
    user_id: str
    otherConfig: dict
    created_at: str
    updated_at: str | None = None


def get_default_config() -> dict:
    return {
        **dict.fromkeys(SENSITIVE_OTHER_FIELDS, ""),
        "maxAnalyzeFiles": settings.MAX_ANALYZE_FILES,
        "llmConcurrency": settings.LLM_CONCURRENCY,
        "llmGapMs": settings.LLM_GAP_MS,
        "outputLanguage": settings.OUTPUT_LANGUAGE,
    }


def _response(config: UserConfig | None, user: User) -> UserConfigResponse:
    saved = decrypt_config(json.loads(config.other_config or "{}"), SENSITIVE_OTHER_FIELDS) if config else {}
    return UserConfigResponse(
        id=config.id if config else "",
        user_id=user.id,
        otherConfig={**get_default_config(), **without_embedding_key(saved)},
        created_at=config.created_at.isoformat() if config and config.created_at else "",
        updated_at=config.updated_at.isoformat() if config and config.updated_at else None,
    )


@router.get("/defaults")
async def get_default_config_endpoint() -> Any:
    """Lu avant la connexion : rien sur le modèle d'IA ni sur son adresse."""
    return {"otherConfig": get_default_config(), "publicRegistrationEnabled": settings.PUBLIC_REGISTRATION_ENABLED}


@router.get("/me", response_model=UserConfigResponse)
async def get_my_config(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
    return _response(result.scalar_one_or_none(), current_user)


@router.put("/me", response_model=UserConfigResponse)
async def update_my_config(
    config_in: UserConfigRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    if config_in.llmConfig is not None:
        raise HTTPException(status_code=403, detail="Le modèle d'IA est réglé par un administrateur, pour tout le monde")
    result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
    config = result.scalar_one_or_none()
    if config is None:
        config = UserConfig(user_id=current_user.id, llm_config="{}", other_config="{}")
        db.add(config)
    if config_in.otherConfig:
        saved = decrypt_config(json.loads(config.other_config or "{}"), SENSITIVE_OTHER_FIELDS)
        saved.update(config_in.otherConfig.model_dump(exclude_none=True))
        config.other_config = json.dumps(encrypt_config(saved, SENSITIVE_OTHER_FIELDS))
    await db.commit()
    await db.refresh(config)
    return _response(config, current_user)


@router.delete("/me")
async def delete_my_config(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """删除当前用户的配置（恢复为默认）"""
    result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
    config = result.scalar_one_or_none()

    if config:
        await db.delete(config)
        await db.commit()

    return {"message": "Configuration supprimée"}
