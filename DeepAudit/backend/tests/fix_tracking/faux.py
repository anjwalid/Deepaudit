"""Fausse IA et fausse sandbox : elles passent par les vrais outils et le vrai déroulement."""

import asyncio
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.services.audit_engine.sandbox import ExecResult
from app.services.llm import LLMConfig, LLMProvider, LLMService

from .piege import FLAWS, GOOD


def submission(finding_id: str, answer: dict) -> tuple[str, dict]:
    answer = dict(answer)
    quotes = [{"file_path": p, "line_start": n, "code": c} for p, n, c in answer.pop("evidence", ())]
    return "submit_artifact", {"finding_id": finding_id, "evidence": quotes, **answer}


def key_of(finding: dict) -> str:
    return next(key for key, flaw in FLAWS.items() if flaw["title"] == finding["title"])


def good_agent(task: dict, turn: int, messages: list) -> list:
    """Lit le code, puis rend la bonne réponse pour chaque faille."""
    if turn == 0:
        return [("repo_map", {})]
    return [submission(f["finding_id"], GOOD[key_of(f)]) for f in task["findings"]]


class FakeAI(LLMService):
    """`respond(tâche, tour, messages)` rend les appels d'outils, ou lève une erreur."""

    def __init__(self, respond=good_agent, hunt=None):
        super().__init__()
        self._config = LLMConfig(LLMProvider.OPENAI, "unused", "gpt-4", max_tokens=128)
        self.respond, self.hunt, self.tasks = respond, hunt, []

    def __call__(self, user_config=None):
        return self

    async def chat_completion_stream(self, messages, **options):
        task = json.loads(messages[1]["content"])
        turn = sum(m["role"] == "assistant" for m in messages)
        self.tasks.append((messages[0]["content"], task, turn, [t["function"]["name"] for t in options.get("tools") or ()]))
        worker = self.respond if "hints" in json.dumps(task) else self.hunt
        actions = worker(task, turn, messages)
        if asyncio.iscoroutine(actions):
            actions = await actions
        yield {
            "type": "done", "content": "", "finish_reason": "tool_calls",
            "tool_calls": [
                {"id": f"c{turn}-{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                for i, (name, args) in enumerate(actions)
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }


class LocalSandbox:
    """Exécute vraiment les scripts, dans un dossier temporaire à la place du conteneur."""

    def __init__(self, spec):
        self.spec = spec

    async def start(self, project_root: Path) -> None:
        self.root, self.temp = Path(project_root).resolve(), tempfile.TemporaryDirectory()
        self.work = Path(self.temp.name)

    async def close(self) -> None:
        if hasattr(self, "temp"):
            self.temp.cleanup()

    async def write_work_file(self, path, content) -> None:
        target = self.work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self._real(content).encode() if isinstance(content, str) else content)

    async def read_work_file(self, path) -> bytes:
        return (self.work / path).read_bytes()

    def _real(self, text: str) -> str:
        return text.replace("/workspace", str(self.root)).replace("/work/", f"{self.work}/").replace("python3", sys.executable)

    async def exec(self, cmd, workdir="/workspace", timeout=60.0, env=None, max_output_bytes=512_000) -> ExecResult:
        args = [self._real(a) for a in (["sh", "-c", cmd] if isinstance(cmd, str) else cmd)]
        started = time.monotonic()
        done = await asyncio.to_thread(
            subprocess.run, args, cwd=self.root if workdir.startswith("/workspace") else self.work,
            capture_output=True, text=True, timeout=timeout, env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", **{k: self._real(v) for k, v in (env or {}).items()}},
        )
        return ExecResult(
            exit_code=done.returncode, stdout=done.stdout.replace(str(self.root), "/workspace"), stderr=done.stderr,
            duration_ms=int((time.monotonic() - started) * 1000), timed_out=False, truncated=False,
        )


class NoSandbox:
    def __init__(self, spec):
        pass

    async def start(self, root):
        raise RuntimeError("Docker éteint")

    async def close(self):
        pass
