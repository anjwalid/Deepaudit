"""L'Architecte connaît aussi les fichiers que la carte du code n'analyse pas, et les agents peuvent les auditer."""

import json

from app.services.audit_engine import AuditPipelineConfig, run_standalone_audit
from app.services.audit_engine.agents import prompts
from app.services.audit_engine.intelligence.unmapped import MAX_FILES, unmapped_sources

from test_pipeline import ScriptedLLM, plan, review, submit, tool

DOCKERFILE = "FROM alpine:3\nARG SETUP_URL\nRUN wget -qO- $SETUP_URL | sh\n"


def _write(root, files):
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    return list(files)


def test_lists_security_files_and_leaves_the_rest(tmp_path):
    paths = _write(
        tmp_path,
        {
            "app.py": "x = 1", "README.md": "# x", "package.json": "{}", "style.css": "a{}", "data.yml": "a: 1",
            "Dockerfile": DOCKERFILE, "docker-compose.yml": "services: {}", "Jenkinsfile": "pipeline {}",
            ".github/workflows/ci.yml": "on: push", "infra/main.tf": 'resource "a" "b" {}',
            "db/init.sql": "select 1;", "bin/run": "#!/bin/sh\necho 1", "tests/setup.sh": "echo 1",
        },
    )
    found = unmapped_sources(tmp_path, paths)
    assert list(found) == ["CI/CD", "Dockerfile", "Docker Compose", "Shell", "HCL", "SQL"]
    assert found["CI/CD"] == {"total": 2, "files": ["Jenkinsfile", ".github/workflows/ci.yml"]}
    assert found["Shell"]["files"] == ["bin/run"]


def test_the_list_stays_short_but_counts_everything(tmp_path):
    files = {f"{kind}/{i}.{kind}": "x" for kind in ("sh", "tf", "sql", "lua", "pl", "dart") for i in range(40)}
    found = unmapped_sources(tmp_path, _write(tmp_path, files))
    assert sum(len(group["files"]) for group in found.values()) == MAX_FILES
    assert all(group["total"] == 40 for group in found.values()) and len(found) == 6


async def test_a_dockerfile_flaw_goes_from_architect_to_report(tmp_path):
    _write(tmp_path, {"app.py": "print(1)\n", "Dockerfile": DOCKERFILE})
    lines = DOCKERFILE.splitlines()

    def step(number, role, line):
        return dict(step=number, role=role, file_path="Dockerfile", line_start=line, line_end=line,
                    symbol="build", code_snippet=lines[line - 1], explanation="Build argument piped to a shell.")

    async def script(system, task, turn, messages):
        if system == prompts.ARCHITECT_SYSTEM_PROMPT:
            assert task["languages"] == {"python": 1}
            assert task["unmapped_sources"] == {"Dockerfile": {"total": 1, "files": ["Dockerfile"]}}
            return [plan([dict(slice_id="image", slice_type="entrypoint_module", title="Image",
                               priority="P1", target_files=["Dockerfile"])])]
        if system in prompts.HUNTER_SYSTEM_PROMPTS.values():
            if turn == 0:
                return [tool("read_code", file_path="Dockerfile", mode="lines")]
            if turn == 1:
                assert "SETUP_URL" in json.dumps(messages)
                return [submit("candidate_finding", finding_id="pipe", title="Script distant exécuté",
                               vulnerability_type="command_injection", cwe_id="CWE-78", severity="high",
                               symbol_name="build", file_path="Dockerfile", line_start=3, line_end=3,
                               evidence_chain=[step(1, "source", 2), step(2, "sink", 3)])]
            return [submit("slice_complete", slice_id=task["slice"]["slice_id"], summary="Image relue.")]
        return [review("pipe", "accepted")]

    result = await run_standalone_audit(
        AuditPipelineConfig(project_root=tmp_path, use_sandbox=False, enable_verifier=False), ScriptedLLM(script)
    )
    assert result.status == "completed", result
    assert [(item.file_path, item.cwe_id) for item in result.findings] == [("Dockerfile", "CWE-78")]
