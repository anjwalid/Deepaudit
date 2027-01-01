"""La case « Vérifier le certificat TLS » : un vrai serveur HTTPS avec un certificat inconnu."""

import datetime
import http.server
import ipaddress
import json
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from test_llm_config_chain import clean_settings  # noqa: F401

from app.api.v1.endpoints import ai_model as api
from app.core.config import settings
from app.services.llm import connection_test
from app.services.llm.factory import LLMFactory
from app.services.llm.service import LLMService
from app.services.llm.types import LLMProvider


@pytest.fixture
def relay(tmp_path, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "relay")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(1).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
        .sign(key, hashes.SHA256())
    )
    pem = tmp_path / "relay.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps({"id": "1", "object": "chat.completion", "created": 1, "model": "m", "choices": [
                {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Hello"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"https://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setattr(settings, "MODEL_ALLOWED_ENDPOINTS", url)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield url
    server.shutdown()


def probe(url, **verify):
    request = api.ModelSettings(llmProvider="openai_compatible", llmApiKey="k", llmModel="m", llmBaseUrl=url, **verify)
    return connection_test.test_connection(request.model_dump())


@pytest.mark.asyncio
@pytest.mark.parametrize("verify, success", [({}, False), ({"llmVerifyTls": True}, False), ({"llmVerifyTls": False}, True)])
async def test_unknown_certificate_is_refused_unless_the_box_is_unchecked(relay, verify, success):
    assert (await probe(relay, **verify)).success is success


def test_saved_choice_reaches_the_audit_and_only_for_a_compatible_service(relay):
    def config(provider, **saved):
        return LLMService({"llmConfig": {"llmProvider": provider, "llmApiKey": "k", "llmModel": "m", **saved}}).config

    off = config("openai_compatible", llmBaseUrl=relay, llmVerifyTls=False)
    on = config("openai_compatible", llmBaseUrl=relay)
    assert (off.verify_tls, on.verify_tls) == (False, True)
    # Changer la case ne doit pas reutiliser l ancienne connexion.
    assert LLMFactory._get_cache_key(off) != LLMFactory._get_cache_key(on)
    assert all(config(p.value, llmVerifyTls=False).verify_tls for p in (LLMProvider.OPENAI, LLMProvider.CLAUDE, LLMProvider.BAIDU))


@pytest.mark.asyncio
async def test_each_failure_says_what_is_wrong(relay, monkeypatch):
    class Broken(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            body = b'{"error": {"message": "modele en panne"}}'
            self.send_response(500)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Broken)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    broken, closed = f"http://127.0.0.1:{server.server_port}/v1", "http://127.0.0.1:1/v1"
    monkeypatch.setattr(settings, "MODEL_ALLOWED_ENDPOINTS", f"{relay},{broken},{closed}")
    try:
        for url, words, category in (
            (relay, "certificat TLS", "connection"),
            (closed, "refuse la connexion", "connection"),
            (broken, "modele en panne", "provider_error"),
        ):
            reply = await probe(url)
            assert words in reply.message and reply.debug["error_category"] == category
    finally:
        server.shutdown()


@pytest.mark.asyncio
async def test_the_server_can_turn_it_off_for_everyone(relay, monkeypatch):
    monkeypatch.setattr(settings, "LLM_VERIFY_TLS", False)
    # Même si « vérifier » était déjà enregistré.
    assert (await probe(relay)).success and (await probe(relay, llmVerifyTls=True)).success
    # Les fournisseurs publics restent verifies.
    assert LLMService({"llmConfig": {"llmProvider": "openai", "llmApiKey": "k", "llmModel": "m"}}).config.verify_tls


@pytest.mark.asyncio
async def test_an_internal_address_that_is_not_allowed_is_named_as_such(monkeypatch):
    """Un nom qui mene a une IP interne : le blocage vient de DeepAudit, pas du service IA."""
    monkeypatch.setattr(settings, "MODEL_ALLOWED_ENDPOINTS", "")
    monkeypatch.setattr("socket.getaddrinfo", lambda *_, **__: [(2, 1, 6, "", ("10.1.2.3", 443))])
    reply = await probe("https://ia.interne.example/v1")
    assert "MODEL_ALLOWED_ENDPOINTS" in reply.message and reply.debug["error_category"] == "connection"
    assert "status_code" not in reply.debug
