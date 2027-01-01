"""Essayer un modèle d'IA avec une vraie question, et expliquer un échec avec des mots simples."""

import time
from dataclasses import dataclass, field
from typing import Any

from .base_adapter import connection_problem
from .factory import NATIVE_ONLY_PROVIDERS, LLMFactory
from .service import LLMService
from .types import DEFAULT_BASE_URLS, LLMMessage, LLMRequest, llm_error_status, sanitized_llm_detail

_STATUS_PROBLEMS = {
    402: ("insufficient_balance", "Solde insuffisant ou quota épuisé. Rechargez le compte puis réessayez"),
    401: ("auth_invalid_key", "Clé API non valide ou expirée. Vérifiez-la puis réessayez"),
    403: ("permission_denied", "Accès refusé à ce modèle. Vérifiez les autorisations de la clé API"),
    429: ("rate_limit", "Limite de fréquence des requêtes API dépassée. Réessayez plus tard"),
}


@dataclass
class ConnectionTest:
    success: bool
    message: str
    model: str | None = None
    response: str | None = None
    debug: dict[str, Any] = field(default_factory=dict)


def _explain(error: Exception, text: str, model: str) -> tuple[str, str]:
    """La catégorie de l'erreur et la phrase à montrer. Le solde passe avant le reste : certains services le signalent en 429."""
    if problem := connection_problem(error):
        return "connection", problem
    status, lower = llm_error_status(error), text.lower()
    for code, problem in _STATUS_PROBLEMS.items():
        if status == code or (status is None and str(code) in text):
            return problem
    if status and status >= 500:
        return "provider_error", (
            f"Le service IA a bien reçu la demande, mais il a répondu une erreur {status}. "
            "La panne vient de ce service ou du modèle demandé"
        )
    if "authentication" in lower:
        return "auth_failed", "Échec de l'authentification. Vérifiez que la clé API est correcte"
    if "timeout" in lower:
        return "timeout", "Délai de connexion dépassé. Vérifiez le réseau ou l'adresse de l'API"
    if "connect" in lower:
        return "connection", "Impossible de se connecter au service API. Vérifiez le réseau ou l'adresse de l'API"
    if "rate" in lower and "limit" in lower:
        return _STATUS_PROBLEMS[429]
    if "model" in lower and ("not found" in lower or "does not exist" in lower):
        return "model_not_found", f"Le modèle '{model}' n'existe pas ou n'est pas accessible"
    return "unknown", text


async def test_connection(llm_config: dict[str, Any]) -> ConnectionTest:
    """Poser une question très courte au modèle. Ne lève pas d'erreur : l'échec est dans le résultat."""
    started = time.monotonic()
    debug: dict[str, Any] = {"provider": llm_config.get("llmProvider")}
    secrets: tuple[str | None, ...] = (llm_config.get("llmApiKey"),)
    model = "unknown"
    try:
        config = LLMService({"llmConfig": llm_config}).config
        secrets, model = (config.api_key, *config.custom_headers.values()), config.model
        adapter = LLMFactory._instantiate_adapter(config)
        debug.update(
            model_used=model,
            base_url_used=config.base_url or DEFAULT_BASE_URLS[config.provider],
            is_native_adapter=config.provider in NATIVE_ONLY_PROVIDERS,
            adapter_type=type(adapter).__name__,
            test_params={"timeout": config.timeout, "temperature": config.temperature, "max_tokens": config.max_tokens},
        )
        if hasattr(adapter, "_litellm_model"):
            debug["litellm_model"] = adapter._litellm_model
        try:
            answer = await adapter.complete(LLMRequest(
                messages=[LLMMessage(role="user", content="Say 'Hello' in one word.")],
                temperature=config.temperature, top_p=config.top_p, max_tokens=config.max_tokens,
                reasoning_effort=config.reasoning_effort, custom_headers=config.custom_headers,
            ))
        finally:
            await adapter.close()
    except Exception as error:
        text = sanitized_llm_detail(str(error), *secrets)
        detail = sanitized_llm_detail(getattr(error, "api_response", None), *secrets)
        category, message = _explain(error, text, model)
        debug.update(error_type=type(error).__name__, error_message=text, error_category=category)
        if detail:
            debug["api_response"] = detail
        if status := getattr(error, "status_code", None):
            debug["status_code"] = status
        if detail and detail not in message:
            message += f" (réponse du fournisseur : {detail})"
        debug["elapsed_time_ms"] = round((time.monotonic() - started) * 1000, 2)
        return ConnectionTest(False, message, debug=debug)

    seconds = time.monotonic() - started
    debug["elapsed_time_ms"] = round(seconds * 1000, 2)
    if answer and answer.finish_reason == "length":
        debug["finish_reason"] = "length"
        return ConnectionTest(
            True, f"Connexion réussie, le modèle a atteint la limite de sortie de {config.max_tokens} tokens", model, debug=debug
        )
    if not answer or not answer.content:
        debug["error_type"] = "empty_response"
        return ConnectionTest(False, "Le LLM a renvoyé une réponse vide. Vérifiez la clé API et la configuration", debug=debug)
    return ConnectionTest(True, f"Connexion réussie ({seconds:.2f}s)", model, answer.content[:100], debug)
