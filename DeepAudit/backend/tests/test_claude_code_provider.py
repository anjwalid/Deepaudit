"""Fournisseur Claude Code, avec une fausse commande « claude »."""

import asyncio
import json
import os
import sys

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints.config import _check_claude_code_access, get_llm_providers
from app.models import User
from app.services.llm.service import LLMService, settings
from app.services.llm.types import FatalLLMError, LLMError

TOOLS = [
    {
        "type": "function",
        "function": {"name": "read_code", "description": "", "parameters": {"type": "object"}},
    }
]
MESSAGES = [
    {"role": "system", "content": "Tu es Chasseur."},
    {"role": "user", "content": "Audite."},
    {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "read_code", "arguments": "{}"}}
        ],
    },
    {"role": "tool", "tool_call_id": "c1", "content": 'ligne "1"\nligne 2'},
]


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """Installe une commande qui note son appel et renvoie la réponse choisie."""

    def install(body: str):
        script = tmp_path / "claude"
        script.write_text(
            f"#!{sys.executable}\nimport json, os, sys, time\n"
            f"sys.path.clear()\nD = {str(tmp_path)!r}\n"
            "a = sys.argv\n"
            "json.dump({'args': a, 'stdin': sys.stdin.read(), 'env': dict(os.environ),"
            " 'system': open(a[a.index('--system-prompt-file') + 1]).read()},"
            " open(D + '/appel.json', 'w'))\n"
            "with open(D + '/nombre', 'a') as f: f.write('x')\n" + body
        )
        script.chmod(0o755)
        monkeypatch.setattr(settings, "CLAUDE_CODE_ENABLED", True)
        monkeypatch.setattr(settings, "CLAUDE_CODE_PATH", str(script))
        return tmp_path

    return install


def service():
    return LLMService({"llmConfig": {"llmProvider": "claude_code"}})


async def test_tool_turn(cli, monkeypatch):
    monkeypatch.setattr(settings, "CLAUDE_CODE_OAUTH_TOKEN", "jeton-test")
    monkeypatch.setenv("DATABASE_URL", "secret-a-ne-pas-transmettre")
    answer = {
        "result": "",
        "usage": {"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 3},
        "structured_output": {
            "text": "ok",
            "tool_calls": [{"name": "read_code", "arguments": {"file_path": "é.py"}}],
        },
    }
    folder = cli(f"print(json.dumps({answer!r}))\n")
    chunks = [
        c
        async for c in service().chat_completion_stream(
            MESSAGES, tools=TOOLS, tool_choice="required"
        )
    ]
    done = chunks[-1]
    assert done["finish_reason"] == "tool_calls"
    assert json.loads(done["tool_calls"][0]["function"]["arguments"]) == {"file_path": "é.py"}
    assert (done["usage"]["prompt_tokens"], done["usage"]["cached_tokens"]) == (15, 5)

    call = json.loads((folder / "appel.json").read_text())
    args = call["args"]
    assert args[args.index("--tools") + 1] == ""
    schema = json.loads(args[args.index("--json-schema") + 1])
    assert schema["properties"]["tool_calls"]["minItems"] == 1
    assert call["system"].startswith("Tu es Chasseur.") and '"read_code"' in call["system"]
    lines = [json.loads(line) for line in call["stdin"].splitlines()]
    assert [line["role"] for line in lines] == ["user", "assistant", "tool"]
    assert lines[-1]["content"] == 'ligne "1"\nligne 2'
    assert call["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "jeton-test"
    assert "DATABASE_URL" not in call["env"] and "SECRET_KEY" not in call["env"]


@pytest.mark.parametrize(
    ("message", "status"),
    [("You've hit your session limit", 402), ("Not logged in · Please run /login", 401)],
)
async def test_account_errors_stop_without_retry(cli, message, status):
    folder = cli(f"print(json.dumps({{'is_error': True, 'result': {message!r}}})); sys.exit(1)\n")
    with pytest.raises(FatalLLMError) as error:
        await service().chat_completion(MESSAGES[:2])
    assert error.value.status_code == status
    assert (folder / "nombre").read_text() == "x"


async def test_missing_structure_is_an_error(cli):
    cli("print(json.dumps({'result': 'texte libre'}))\n")
    with pytest.raises(LLMError):
        await service().chat_completion(MESSAGES, tools=TOOLS)


async def test_cancel_kills_the_command(cli):
    folder = cli("open(D + '/pid', 'w').write(str(os.getpid())); time.sleep(60)\n")
    task = asyncio.create_task(service().chat_completion(MESSAGES[:2]))
    for _ in range(100):
        if (folder / "pid").exists() and (folder / "pid").read_text():
            break
        await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(ProcessLookupError):
        os.kill(int((folder / "pid").read_text()), 0)


async def test_disabled_by_default():
    with pytest.raises(FatalLLMError, match="CLAUDE_CODE_ENABLED"):
        await service().chat_completion(MESSAGES[:2])


async def test_only_admins_can_select_it(monkeypatch):
    admin, client = User(id="a", role="admin"), User(id="c", role="member")

    async def listed(user):
        return "claude_code" in [p["id"] for p in (await get_llm_providers(user))["providers"]]

    assert not await listed(admin)
    monkeypatch.setattr(settings, "CLAUDE_CODE_ENABLED", True)
    assert await listed(admin) and not await listed(client)
    _check_claude_code_access("claude_code", admin)
    with pytest.raises(HTTPException):
        _check_claude_code_access("claude_code", client)
