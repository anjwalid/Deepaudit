"""
LLM适配器基类
"""

import asyncio
import socket
import ssl
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
import httpx

from .types import (
    ENDPOINT_ERROR,
    FatalLLMError, LLMConfig, LLMRequest, LLMResponse, LLMProvider, LLMError,
    is_allowlisted_endpoint, llm_error_status, resolve_public_endpoint, sanitized_llm_detail,
)


def connection_problem(error: Optional[BaseException]) -> Optional[str]:
    """Pourquoi le service IA n'a pas pu être joint, ou None s'il a répondu.

    Les bibliothèques transforment une panne de réseau en « erreur 500 » : la vraie cause reste dans la chaîne d'exceptions.
    """
    chain, seen, todo = [], set(), [error]
    while todo:
        item = todo.pop()
        if isinstance(item, BaseException) and id(item) not in seen:
            seen.add(id(item))
            chain.append(item)
            todo += [item.__cause__, item.__context__, getattr(item, "original_error", None)]
    if any(isinstance(item, ValueError) and str(item) == ENDPOINT_ERROR for item in chain):
        return (
            "DeepAudit bloque cette adresse, car elle est interne et n'est pas autorisée. "
            "Ajoutez l'URL de base exacte à MODEL_ALLOWED_ENDPOINTS dans backend/.env, puis relancez le backend"
        )
    if not any(isinstance(item, httpx.TransportError) for item in chain):
        return None
    if any(isinstance(item, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(item) for item in chain):
        return (
            "Le certificat TLS du service IA est refusé. Ajoutez le certificat de l'entreprise au serveur, "
            "ou décochez la vérification du certificat pour un test"
        )
    if any(isinstance(item, ssl.SSLError) for item in chain):
        return "Le service IA ne répond pas en HTTPS à cette adresse. Vérifiez http ou https, et le port"
    if any(isinstance(item, socket.gaierror) for item in chain):
        return "Le nom du service IA est introuvable depuis le serveur. Vérifiez l'adresse ou le DNS du conteneur"
    if any(isinstance(item, ConnectionRefusedError) for item in chain):
        return "Le service IA refuse la connexion. Vérifiez le port et que le service est démarré"
    if any(isinstance(item, httpx.ConnectTimeout) for item in chain):
        return "Le service IA est injoignable : aucune réponse. Vérifiez l'adresse et le pare-feu"
    if any(isinstance(item, httpx.TimeoutException) for item in chain):
        return None
    return "La connexion au service IA a échoué. Vérifiez l'adresse, le port et le réseau"


async def _reject_redirect(response):
    if response.has_redirect_location:
        # Provider URLs can contain credentials (for example Baidu's OAuth query).
        raise httpx.HTTPStatusError("Model endpoint returned a redirect", request=response.request, response=response)


def model_http_client(base_url: Optional[str], timeout, verify: bool = True) -> httpx.AsyncClient:
    hooks = {"response": [_reject_redirect]}
    if not base_url or is_allowlisted_endpoint(base_url):
        return httpx.AsyncClient(timeout=timeout, follow_redirects=False, event_hooks=hooks, verify=verify)

    # Each client belongs to one relay origin. Connect to the checked IP while
    # preserving the HTTP Host header and the original TLS certificate/SNI name.
    origin = httpx.URL(base_url)

    async def pin_destination(request: httpx.Request):
        url = request.url
        if (url.scheme, url.raw_host, url.port) != (origin.scheme, origin.raw_host, origin.port):
            raise ValueError("L'adresse de requête du modèle ne correspond pas à la configuration")
        host = url.raw_host.decode("ascii")
        port = url.port or (443 if url.scheme == "https" else 80)
        # HTTPX's connect timeout starts after request hooks. Bound DNS here as
        # well; streaming callers also carry their absolute first-token deadline.
        async with asyncio.timeout(request.extensions.get("timeout", {}).get("connect")):
            addresses = await asyncio.to_thread(resolve_public_endpoint, host, port)
        request.extensions["sni_hostname"] = host
        request.url = url.copy_with(host=addresses[0])

    hooks["request"] = [pin_destination]
    return httpx.AsyncClient(timeout=timeout, follow_redirects=False, event_hooks=hooks, trust_env=False, verify=verify)


class BaseLLMAdapter(ABC):
    """LLM适配器基类"""
    
    def __init__(self, config: LLMConfig):
        self.config = config
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def client(self) -> httpx.AsyncClient:
        """获取HTTP客户端"""
        if self._client is None:
            self._client = model_http_client(
                self.config.base_url, self.config.timeout, self.config.verify_tls
            )
        return self._client
    
    @abstractmethod
    async def complete(self, request: LLMRequest) -> LLMResponse:
        """发送请求并获取响应"""
        pass
    
    def get_provider(self) -> LLMProvider:
        """获取提供商名称"""
        return self.config.provider
    
    def get_model(self) -> str:
        """获取模型名称"""
        return self.config.model
    
    async def validate_config(self) -> bool:
        """验证配置是否有效"""
        if not self.config.api_key:
            raise LLMError(
                "Clé API non configurée",
                self.config.provider
            )
        return True
    
    async def with_timeout(self, coro, timeout_seconds: Optional[int] = None) -> Any:
        """处理超时"""
        timeout = timeout_seconds or self.config.timeout
        try:
            return await asyncio.wait_for(coro, timeout=timeout)
        except asyncio.TimeoutError:
            raise LLMError(
                f"Délai de requête dépassé ({timeout}s)",
                self.config.provider
            )
    
    def handle_error(self, error: Any, context: str = "", api_response: str = None) -> None:
        """处理API错误

        Args:
            error: 原始异常
            context: 错误上下文描述
            api_response: API 服务器返回的原始响应信息
        """
        if isinstance(error, FatalLLMError):
            raise error
        message = str(error)
        status_code = llm_error_status(error, api_response=api_response)

        # 如果错误本身已经有 api_response，优先使用
        if api_response is None:
            api_response = getattr(error, 'api_response', None)
        if status_code in (401, 402, 403):
            api_response = sanitized_llm_detail(api_response or message, self.config.api_key, *self.config.custom_headers.values())

        # 针对不同错误类型提供更详细的信息
        if "Délai" in message or "\u8d85\u65f6" in message or "timeout" in message.lower():
            message = f"Délai de requête dépassé ({self.config.timeout}s). Suggestions :\n1. Vérifiez la connexion réseau\n2. Essayez d'augmenter le délai\n3. Vérifiez l'adresse de l'API"
        elif status_code == 402:
            message = f"Solde insuffisant ou quota épuisé. Rechargez le compte puis réessayez"
        elif status_code == 401 or status_code == 403:
            message = f"Échec de l'authentification API. Suggestions :\n1. Vérifiez la configuration de la clé API\n2. Vérifiez que la clé API est valide et n'a pas expiré\n3. Vérifiez les autorisations de la clé API"
        elif status_code == 429:
            message = f"Limite de fréquence des appels API dépassée. Suggestions :\n1. Patientez avant de réessayer\n2. Réduisez le parallélisme\n3. Augmentez l'intervalle entre les requêtes"
        elif status_code and status_code >= 500:
            message = f"Service API en erreur ({status_code}). Suggestions :\n1. Réessayez plus tard\n2. Consultez la page d'état du fournisseur\n3. Essayez un autre fournisseur LLM"

        full_message = f"{context}: {message}" if context else message

        raise LLMError(
            full_message,
            self.config.provider,
            status_code,
            error,
            api_response=api_response
        )
    
    async def retry(self, fn, max_attempts: int = 3, delay: float = 1.0) -> Any:
        """重试逻辑"""
        last_error = None
        
        for attempt in range(max_attempts):
            try:
                return await fn()
            except Exception as error:
                last_error = error
                fatal = FatalLLMError.from_provider(error, self.config)
                if fatal is not None:
                    raise fatal from None
                status_code = getattr(error, 'status_code', None)
                
                # 如果是4xx错误（客户端错误），不重试
                if status_code and 400 <= status_code < 500:
                    raise error
                
                # 最后一次尝试时不等待
                if attempt < max_attempts - 1:
                    # 指数退避
                    await asyncio.sleep(delay * (2 ** attempt))
        
        raise last_error
    
    def build_headers(self, additional_headers: Dict[str, str] = None) -> Dict[str, str]:
        """构建请求头"""
        headers = {
            "Content-Type": "application/json",
        }
        if additional_headers:
            headers.update(additional_headers)
        if self.config.custom_headers:
            headers.update(self.config.custom_headers)
        return headers
    
    async def close(self):
        """关闭客户端"""
        if self._client:
            await self._client.aclose()
            self._client = None






