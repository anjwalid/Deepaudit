"""Le langage n'est jamais demandé : il est reconnu dans les fichiers ou dans l'extrait collé."""

import json
import time
import zipfile
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.api.v1.endpoints import agent_tasks, projects, scan
from app.models.project import Project
from app.services.languages import detect_code_language, save_project_languages
from app.services.linguist import analyze_files


def _report(files):
    contents = {path: text if isinstance(text, bytes) else text.encode() for path, text in files.items()}
    return analyze_files(contents, contents.__getitem__)


@pytest.mark.parametrize(
    "path,content,expected",
    [
        ("Dockerfile", "FROM scratch", "Dockerfile"),
        ("infra/main.tf", 'resource "x" "y" {}', "HCL"),
        ("bin/deploy", "#!/usr/bin/env -S python3 -u\nprint(1)", "Python"),
        ("bin/run", "#!/bin/sh\necho 1", "Shell"),
        ("a.html.erb", "<%= 1 %>", "HTML+ERB"),
        ("util.h", "#include <vector>\nnamespace a { std::vector<int> v; }", "C++"),
        ("util.h", "int add(int a, int b);", "C"),
        ("View.h", "#import <UIKit/UIKit.h>\n@interface View\n@end", "Objective-C"),
        ("settings", "# vim: ft=ruby\nx = 1", "Ruby"),
        ("data.unknown", '<?xml version="1.0"?><a/>', "XML"),
        ("i18n.ts", '<?xml version="1.0"?>\n<!DOCTYPE TS>\n<TS></TS>', "XML"),
        ("utf16.sql", "select 1".encode("utf-16"), "SQL"),
    ],
)
def test_file_language(path, content, expected):
    assert _report({path: content}).files == {path: expected}


def test_every_file_is_accounted_for():
    report = _report(
        {
            "src/a.py": "x", "src/b.py": "x", "ui/x.tsx": "x", "tool.sh": "x", "README.md": "x",
            "empty.py": "", "logo.png": "x", "blob": b"a\0b", "policy.sentinel": "x",
            "node_modules/a.js": "x", "layout/checkout/a.go": "package a",
        }
    )
    assert report.names == ["Python", "Go", "Shell", "TypeScript"]
    stored = report.as_json()
    assert stored["languages"][-1] == {"name": "Markdown", "type": "prose", "files": 1}
    assert stored["unrecognized"] == ["policy.sentinel"]
    assert (stored["binary"], stored["empty"], stored["ignored"]) == (2, 1, 1)
    assert stored["total"] == 11 == sum(x["files"] for x in stored["languages"]) + 1 + 2 + 1 + 1


def test_shared_extension_follows_the_neighbours():
    perl = "use strict;\nmy $x = 1;"
    assert _report({"a.pro": "zzz", "b.pro": "TEMPLATE = app\nHEADERS += a.h\nSOURCES += a.cpp"}).files["a.pro"] == "QMake"
    assert _report({"lib/A.pm": perl, "t/x.t": "1;"}).files["t/x.t"] == "Perl"


@pytest.mark.parametrize("name", ["a.h", "a.m", "a.pl", "a.ts", "a.sql", "a.cs", "a.inc", "a.r", "a.v", "a"])
def test_hostile_file_stays_fast(name):
    start = time.perf_counter()
    for text in ("(" * 60_000, "a " * 30_000, "\n" * 60_000, " " * 60_000, "/*" * 30_000, "-*-" * 20_000, "vim:" * 15_000):
        _report({name: text})
    assert time.perf_counter() - start < 8


SNIPPETS = {
    "python": "import os\n\ndef run(cmd):\n    if cmd:\n        os.system(cmd)\n",
    "javascript": "const app = require('express')();\napp.get('/', (req, res) => {\n  res.send(eval(req.query.q));\n});",
    "typescript": "export const total = (items: number[]): number => {\n  return items.reduce((a, b) => a + b, 0);\n};\ninterface User { id: string }",
    "java": "import java.sql.*;\npublic class A {\n  public static void main(String[] args) {\n    System.out.println(1);\n  }\n}",
    "go": 'package main\n\nimport "fmt"\n\nfunc main() {\n\tx := 1\n\tfmt.Println(x)\n}',
    "rust": 'fn main() {\n    let mut x = 1;\n    println!("{}", x);\n}',
    "cpp": '#include <stdio.h>\nint main(void) {\n  char b[8];\n  gets(b);\n  printf("%s", b);\n}',
    "csharp": "using System;\nnamespace App {\n  class P { static void Main() { Console.WriteLine(1); } }\n}",
    "php": "$id = $_GET['id'];\n$db->query(\"select * from t where id=$id\");",
    "ruby": "class User\n  attr_reader :name\n  def initialize(name)\n    @name = name\n  end\nend",
    "swift": "import Foundation\nfunc add(a: Int, b: Int) -> Int {\n  return a + b\n}",
    "kotlin": 'data class User(val id: Int)\nfun main() {\n    val u = User(1)\n    println(u)\n}',
    "sql": "select id, name\nfrom users\nwhere id = 1",
    "shell": "#!/usr/bin/env bash\nrm -rf $1",
    "json": '{"a": [1, 2]}',
    "text": "Bonjour, voici ma question.",
}


@pytest.mark.parametrize("language", SNIPPETS)
def test_snippet_language(language):
    assert detect_code_language(SNIPPETS[language]) == language


def test_known_file_extension_wins():
    assert detect_code_language("x = 1", "script.rb") == "ruby"


@pytest.mark.parametrize("text", ["let a:" * 50_000, "(a: string " * 30_000, "\n" * 300_000, "[" * 200_000])
def test_hostile_text_stays_fast(text):
    start = time.perf_counter()
    detect_code_language(text)
    assert time.perf_counter() - start < 2


async def _languages(sessions, project_id):
    async with sessions() as db:
        return json.loads((await db.get(Project, project_id)).programming_languages)


@pytest.fixture
async def project(rbac_sessions):
    async with rbac_sessions() as db:
        db.add_all(
            [
                Project(id="git", owner_id="owner", name="Git", repository_type="github",
                        repository_url="https://github.com/example/repo"),
                Project(id="zip", owner_id="owner", name="Zip", source_type="zip"),
            ]
        )
        await db.commit()


async def test_repository_is_downloaded_read_then_erased(project, rbac_sessions, tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "AsyncSessionLocal", rbac_sessions)
    (tmp_path / "main.go").write_text("package main")
    (tmp_path / "Dockerfile").write_text("FROM scratch")
    (tmp_path / "lien.py").symlink_to("/etc/passwd")
    download, erase = AsyncMock(return_value=(str(tmp_path), "empreinte")), MagicMock()
    monkeypatch.setattr(projects, "load_project_workspace", download)
    monkeypatch.setattr(projects, "cleanup_workspace", erase)
    await projects._detect_project_languages("git", "owner")
    assert await _languages(rbac_sessions, "git") == ["Dockerfile", "Go"]
    erase.assert_called_once_with(download.await_args.args[1])

    download.side_effect = RuntimeError("panne")
    await projects._detect_project_languages("git", "owner")
    assert await _languages(rbac_sessions, "git") == ["Dockerfile", "Go"]
    assert erase.call_count == 2

    # Un compte sans droit sur le projet ne déclenche aucun téléchargement.
    download.reset_mock()
    await projects._detect_project_languages("git", "outsider")
    download.assert_not_awaited()


async def test_manual_choice_wins_until_automatic_is_restored(project, rbac_sessions, rbac_client):
    from tests.test_project_rbac import _login

    async def detect(files):
        async with rbac_sessions() as db:
            await save_project_languages(db, "zip", _report(files))
            await db.commit()

    _login(rbac_client, "owner")
    chosen = {"programming_languages": ["Python", "Go"], "languages_manual": True}
    assert (await rbac_client.put("/projects/zip", json=chosen)).json()["languages_manual"] is True
    await detect({"a.rs": "x"})
    assert await _languages(rbac_sessions, "zip") == ["Python", "Go"]
    project = (await rbac_client.put("/projects/zip", json={"languages_manual": False})).json()
    assert json.loads(project["programming_languages"]) == ["Rust"]
    assert json.loads(project["language_report"])["languages"] == [{"name": "Rust", "type": "programming", "files": 1}]
    too_long = {"programming_languages": ["x" * 61], "languages_manual": True}
    assert (await rbac_client.put("/projects/zip", json=too_long)).status_code == 422


async def test_uploaded_archive_sets_languages(project, rbac_sessions, rbac_client, tmp_path, monkeypatch):
    from app.core.config import settings
    from tests.test_project_rbac import _login

    monkeypatch.setattr(settings, "ZIP_STORAGE_PATH", str(tmp_path))
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w") as content:
        content.writestr("app/main.py", "x = 1")
        content.writestr("app/schema.proto", "syntax = \"proto3\";")
        content.writestr("node_modules/a.js", "1")
    _login(rbac_client, "owner")
    response = await rbac_client.post(
        "/projects/zip/zip", files={"file": ("a.zip", archive.getvalue(), "application/zip")}
    )
    assert response.status_code == 200, response.text
    assert await _languages(rbac_sessions, "zip") == ["Python"]


async def test_agent_audit_refreshes_languages(project, rbac_sessions, tmp_path, monkeypatch):
    monkeypatch.setattr(agent_tasks, "async_session_factory", rbac_sessions)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/lib.rs").write_text("fn main() {}")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules/a.js").write_text("1")
    await agent_tasks._refresh_project_languages("git", (str(tmp_path), "empreinte"))
    assert await _languages(rbac_sessions, "git") == ["Rust"]


@pytest.mark.parametrize("payload,expected", [({}, "python"), ({"language": "go"}, "go"), ({"filename": "a.rb"}, "ruby")])
async def test_instant_analysis_reports_the_detected_language(rbac_client, monkeypatch, payload, expected):
    from tests.test_project_rbac import _login

    analyze = AsyncMock(return_value={"issues": [], "quality_score": 90})
    monkeypatch.setattr(scan.LLMService, "analyze_code_with_rules", analyze)
    _login(rbac_client, "owner")
    response = await rbac_client.post("/scan/instant", json={"code": SNIPPETS["python"], **payload})
    assert response.status_code == 200, response.text
    assert response.json()["language"] == expected
    assert analyze.await_args.args[1] == expected
