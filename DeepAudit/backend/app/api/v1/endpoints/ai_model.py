"""Le modèle d'IA commun. Un administrateur le règle ; les membres savent seulement s'il est prêt."""

import json
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.core.config import OptionalTopP, settings
from app.db.session import get_db
from app.models.administration import SharedModel
from app.models.user import User
from app.models.user_config import UserConfig
from app.services import admin_log, load, shared_model, work_queue
from app.services.llm.connection_test import test_connection as try_model
from app.services.llm.factory import NATIVE_ONLY_PROVIDERS, LLMFactory
from app.services.llm.service import LLMService
from app.services.llm.types import (
    DEFAULT_BASE_URLS,
    LLMProvider,
    custom_endpoints_enabled,
    parse_custom_headers,
    trusted_model_endpoint,
)

router = APIRouter()

# Jamais renvoyés au navigateur, même à un administrateur.
SECRETS = ("llmApiKey", "llmCustomHeaders")
PROVIDERS = {
    LLMProvider.OPENAI: ("OpenAI", "international"),
    LLMProvider.CLAUDE: ("Anthropic Claude", "international"),
    LLMProvider.GEMINI: ("Google Gemini", "international"),
    LLMProvider.XAI: ("xAI", "international"),
    LLMProvider.MISTRAL: ("Mistral AI", "international"),
    LLMProvider.AZURE: ("Azure OpenAI / AI Foundry", "international"),
    LLMProvider.OPENROUTER: ("OpenRouter", "aggregator"),
    LLMProvider.SILICONFLOW: ("SiliconFlow", "aggregator"),
    LLMProvider.GROQ: ("Groq", "aggregator"),
    LLMProvider.TOGETHER: ("Together AI", "aggregator"),
    LLMProvider.FIREWORKS: ("Fireworks AI", "aggregator"),
    LLMProvider.DEEPSEEK: ("DeepSeek", "china"),
    LLMProvider.QWEN: ("Qwen", "china"),
    LLMProvider.ZHIPU: ("Zhipu AI", "china"),
    LLMProvider.MOONSHOT: ("Moonshot AI", "china"),
    LLMProvider.BAIDU: ("Baidu", "china"),
    LLMProvider.MINIMAX: ("MiniMax", "china"),
    LLMProvider.DOUBAO: ("Doubao", "china"),
    LLMProvider.OLLAMA: ("Ollama", "local"),
    LLMProvider.OPENAI_COMPATIBLE: ("Custom OpenAI-compatible relay", "custom"),
    LLMProvider.CLAUDE_CODE: ("Claude Code (abonnement personnel)", "local"),
}


class ModelSettings(BaseModel):
    """Ce que l'administrateur envoie. Une clé ou des en-têtes absents gardent leur valeur."""

    model_config = ConfigDict(extra="forbid")

    llmProvider: str
    llmApiKey: str | None = None
    llmModel: str = Field("", max_length=200)
    llmBaseUrl: str | None = None
    llmCustomHeaders: str | None = None
    llmVerifyTls: bool = True
    llmReasoningEffort: Literal["", "none", "low", "medium", "high", "xhigh", "max"] = ""
    llmTemperature: float = Field(0.1, ge=0, le=2)
    llmTopP: OptionalTopP = None
    llmMaxTokens: int = Field(4096, ge=1, le=1_000_000)
    llmTimeout: int = Field(150_000, ge=1_000, le=3_600_000)  # millisecondes
    llmFirstTokenTimeout: int = Field(180, ge=1, le=3_600)
    llmStreamTimeout: int = Field(120, ge=1, le=3_600)
    agentTimeout: int = Field(1_800, ge=1, le=86_400)
    subAgentTimeout: int = Field(1_800, ge=1, le=86_400)
    toolTimeout: int = Field(60, ge=1, le=3_600)

    _endpoint = field_validator("llmBaseUrl")(trusted_model_endpoint)

    @field_validator("llmProvider")
    @classmethod
    def known_provider(cls, value: str) -> str:
        provider = LLMService._parse_provider(value)
        if provider == LLMProvider.CLAUDE_CODE and not settings.CLAUDE_CODE_ENABLED:
            raise ValueError("Claude Code n'est pas activé sur ce serveur")
        return provider.value

    @field_validator("llmCustomHeaders", mode="before")
    @classmethod
    def readable_headers(cls, value: Any) -> Any:
        headers = parse_custom_headers(value)
        return json.dumps(headers, ensure_ascii=False) if isinstance(value, dict) else value


class Candidate(BaseModel):
    user_id: str
    name: str
    provider: str
    model: str
    address: str


class ModelResponse(BaseModel):
    source: Literal["screen", "server", "none"]
    ready: bool
    settings: dict[str, Any]
    has_key: bool
    has_headers: bool
    key_unreadable: bool
    server_key: bool
    tls_check_off_by_server: bool
    allow_custom_addresses: bool
    updated_by: str | None
    updated_at: datetime | None
    # Modèles enregistrés avant par des administrateurs, quand aucun n'a encore été choisi.
    candidates: list[Candidate]
    personal_keys: int


class TestResponse(BaseModel):
    success: bool
    message: str
    model: str | None = None
    response: str | None = None
    debug: dict[str, Any] | None = None


class Adopt(BaseModel):
    user_id: str


def _server_defaults() -> dict[str, Any]:
    """Les valeurs de .env, sans aucune clé."""
    return {
        "llmProvider": LLMService._parse_provider(settings.LLM_PROVIDER).value,
        "llmModel": settings.LLM_MODEL or "",
        "llmBaseUrl": settings.LLM_BASE_URL or "",
        "llmVerifyTls": settings.LLM_VERIFY_TLS,
        "llmReasoningEffort": settings.LLM_REASONING_EFFORT or "",
        "llmTemperature": settings.LLM_TEMPERATURE,
        "llmTopP": settings.LLM_TOP_P,
        "llmMaxTokens": settings.LLM_MAX_TOKENS,
        "llmTimeout": settings.LLM_TIMEOUT * 1000,
        "llmFirstTokenTimeout": settings.LLM_FIRST_TOKEN_TIMEOUT,
        "llmStreamTimeout": settings.LLM_STREAM_TIMEOUT,
        "agentTimeout": settings.AGENT_TIMEOUT_SECONDS,
        "subAgentTimeout": settings.SUB_AGENT_TIMEOUT_SECONDS,
        "toolTimeout": settings.TOOL_TIMEOUT_SECONDS,
    }


def _is_admin_account():
    return User.is_active.is_(True) & or_(User.role == "admin", User.is_superuser.is_(True))


async def _candidates(db: AsyncSession) -> list[Candidate]:
    rows = await db.execute(
        select(User, UserConfig.llm_config).join(UserConfig, UserConfig.user_id == User.id)
        .where(_is_admin_account()).order_by(User.email)
    )
    found = []
    for user, raw in rows:
        config = shared_model.parse(raw)
        if config.get("llmProvider"):
            found.append(Candidate(
                user_id=user.id, name=user.full_name or user.email, provider=config["llmProvider"],
                model=config.get("llmModel") or "", address=config.get("llmBaseUrl") or "",
            ))
    return found


async def _describe(db: AsyncSession) -> ModelResponse:
    row = await db.get(SharedModel, 1)
    config, key_lost = await shared_model.read(db)
    ready = shared_model.is_usable(config)
    shown = {**_server_defaults(), **{key: value for key, value in config.items() if key not in SECRETS and value is not None}}
    if config and config["llmProvider"] != _server_defaults()["llmProvider"]:
        # L'adresse et le modèle de .env appartiennent à un autre fournisseur.
        shown.update(llmModel=config.get("llmModel") or "", llmBaseUrl=config.get("llmBaseUrl") or "")
    if not settings.LLM_VERIFY_TLS:
        shown["llmVerifyTls"] = False
    provider = LLMProvider(shown["llmProvider"])
    return ModelResponse(
        source="screen" if row else "server" if ready else "none", ready=ready, settings=shown,
        has_key=bool(config.get("llmApiKey")), has_headers=bool(config.get("llmCustomHeaders")), key_unreadable=key_lost,
        server_key=bool(LLMService.env_api_key(provider)), tls_check_off_by_server=not settings.LLM_VERIFY_TLS,
        allow_custom_addresses=custom_endpoints_enabled(), updated_by=row.updated_by if row else None,
        updated_at=row.updated_at if row else None, candidates=[] if row else await _candidates(db),
        personal_keys=await db.scalar(select(func.count(UserConfig.id)).where(UserConfig.llm_config.not_in(("", "{}")))) or 0,
    )


async def _complete(db: AsyncSession, body: ModelSettings) -> dict[str, Any]:
    """Ajouter la clé déjà enregistrée, seulement si elle repart au même endroit qu'avant."""
    saved, _ = await shared_model.read(db)
    config = body.model_dump()
    same_place = (
        saved.get("llmProvider") == body.llmProvider
        and (saved.get("llmBaseUrl") or "").rstrip("/") == (body.llmBaseUrl or "").rstrip("/")
    )
    for field in SECRETS:
        if config[field] is None and saved.get(field):
            if not same_place:
                raise HTTPException(
                    status_code=400, detail="L'adresse ou le fournisseur a changé : saisissez à nouveau la clé et les en-têtes"
                )
            config[field] = saved[field]
    if not settings.LLM_VERIFY_TLS:
        config["llmVerifyTls"] = saved.get("llmVerifyTls", True)  # le choix du serveur n'est pas celui de l'écran
    return config


@router.get("/status")
async def get_status(
    db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, Any]:
    """Pour tous : un audit peut-il partir ? Sinon, pourquoi."""
    try:
        await shared_model.require(db, current_user.id)
    except shared_model.ModelUnavailable as problem:
        return {"ready": False, "reason": problem.detail}
    return {"ready": True, "reason": None}


@router.get("/providers")
async def get_providers(current_user: User = Depends(deps.get_current_admin)) -> dict[str, Any]:
    return {"providers": [
        {
            "id": provider.value, "name": name, "category": category,
            "adapter": "native" if provider in NATIVE_ONLY_PROVIDERS else "litellm",
            "defaultModel": LLMFactory.get_default_model(provider), "models": LLMFactory.get_available_models(provider),
            "defaultBaseUrl": DEFAULT_BASE_URLS[provider], "requiresApiKey": provider not in shared_model.KEYLESS,
            "requiresBaseUrl": provider in shared_model.NEEDS_ADDRESS,
            "supportsReasoningEffort": provider not in NATIVE_ONLY_PROVIDERS,
        }
        for provider, (name, category) in PROVIDERS.items()
        if provider != LLMProvider.CLAUDE_CODE or settings.CLAUDE_CODE_ENABLED
    ]}


@router.get("", response_model=ModelResponse)
async def get_model(
    db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_admin)
) -> ModelResponse:
    return await _describe(db)


@router.post("/test", response_model=TestResponse)
async def test_model(
    body: ModelSettings, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_admin)
) -> Any:
    """Essayer sans enregistrer."""
    return asdict(await try_model(await _complete(db, body)))


async def _save(db: AsyncSession, config: dict[str, Any], user: User, background: BackgroundTasks) -> ModelResponse:
    """Un modèle qui ne répond pas n'est jamais enregistré : il arrêterait tous les audits."""
    result = await try_model(config)
    if not result.success:
        raise HTTPException(status_code=400, detail=f"Rien n'a été enregistré. {result.message}")
    await shared_model.write(db, config, user.full_name or user.email)
    admin_log.record(db, user, "model.update", detail=f"{config['llmProvider']} : {result.model}")
    await load.record_model(db, datetime.now(UTC))
    await db.commit()
    background.add_task(work_queue.run_waiting)  # des audits attendaient peut-être ce modèle
    return await _describe(db)


@router.put("", response_model=ModelResponse)
async def update_model(
    body: ModelSettings, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> ModelResponse:
    return await _save(db, await _complete(db, body), current_user, background_tasks)


@router.post("/adopt", response_model=ModelResponse)
async def adopt_model(
    body: Adopt, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> ModelResponse:
    """Reprendre le modèle qu'un administrateur avait enregistré pour lui."""
    raw = await db.scalar(
        select(UserConfig.llm_config).join(User, User.id == UserConfig.user_id).where(User.id == body.user_id, _is_admin_account())
    )
    config = shared_model.parse(raw)
    if not config.get("llmProvider"):
        raise HTTPException(status_code=404, detail="Ce modèle n'existe plus")
    try:
        ModelSettings(**{key: value for key, value in config.items() if value is not None})
    except ValidationError as error:
        raise HTTPException(status_code=400, detail=f"Ce modèle n'est plus valide : {error.errors()[0]['msg']}") from error
    return await _save(db, config, current_user, background_tasks)


@router.delete("", response_model=ModelResponse)
async def reset_model(
    db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_admin)
) -> ModelResponse:
    """Revenir au modèle du fichier .env."""
    if row := await db.get(SharedModel, 1, with_for_update=True):
        await db.delete(row)
        admin_log.record(db, current_user, "model.reset")
        await load.record_model(db, None)
        await db.commit()
    return await _describe(db)


@router.delete("/personal-keys", response_model=ModelResponse)
async def erase_personal_keys(
    db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_admin)
) -> ModelResponse:
    """Effacer les anciens modèles personnels : ils ne servent plus et gardent des clés pour rien."""
    done = await db.execute(
        update(UserConfig).where(UserConfig.llm_config.not_in(("", "{}"))).values(llm_config="{}").execution_options(synchronize_session=False)
    )
    admin_log.record(db, current_user, "model.personal_keys_erased", detail=str(done.rowcount))
    await db.commit()
    return await _describe(db)

