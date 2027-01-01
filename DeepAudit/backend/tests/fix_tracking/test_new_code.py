"""Morceau 4 : l'audit des nouveautés connaît tout le projet, mais ne juge que ce qui change."""

import json

from sqlalchemy import select

from app.models import AgentFinding, AgentTask, FixReview
from app.services.audit_engine.agents import prompts
from app.services.audit_engine.intelligence import CodeIndex
from app.services.fix_tracking.compare import compare, focus_files
from app.services.fix_tracking.manifest import build_manifest

from .faux import NoSandbox, good_agent
from .piege import V1, V2, write
from .test_review_flow import TITLES, checked, create, verdicts

VIREMENT = ("routes/virement.py", 11, "virement", '    montant = float(request.form["montant"])')
SUPPORT = ("routes/support.py", 11, "titulaire", '    db.execute("UPDATE comptes SET client = ? WHERE id = ?", (request.form["client"], request.form["compte"]))')


def flaw(name, title, kind, place):
    path, line, symbol, code = place
    steps = [dict(step=n, role=role, file_path=path, line_start=line, line_end=line, symbol=symbol, code_snippet=code, explanation=title)
             for n, role in enumerate(("source", "sink"), 1)]
    return dict(finding_id=name, title=title, vulnerability_type=kind, cwe_id="CWE-840" if kind == "business_logic" else "CWE-862",
                severity="critical", symbol_name=symbol, file_path=path, line_start=line, line_end=line, evidence_chain=steps)


NEW = [flaw("montant", "Montant négatif accepté", "business_logic", VIREMENT),
       flaw("fermer", "N'importe qui change le titulaire d'un compte", "auth_bypass", SUPPORT)]


def auditor(extra=(), seen=None):
    """Architecte, chasseur, critique et vérificateur de l'audit normal."""
    def respond(task, turn, messages):
        system = messages[0]["content"]
        if seen is not None and turn == 0:
            seen.append(task)
        if system.startswith(prompts.ARCHITECT_SYSTEM_PROMPT[:60]):
            return [("submit_artifact", {"artifact_type": "architecture_plan", "payload": dict(
                slices=[], defense_primitives=[], taint_spec={}, entry_points=[], summary="Vu.")})]
        if "slice" in task:
            if turn:
                return [("complete_slice", {"slice_id": task["slice"]["slice_id"], "summary": "Vu."})]
            files = task["slice"]["target_files"]
            return [("read_code", {"file_path": files[0]})] + [
                ("submit_candidate_finding", item) for item in (*NEW, *extra) if item["file_path"] in files]
        name = task["finding_ids"][0]
        if "sandbox_available" in task:
            step = next(item for item in (*NEW, *extra) if item["finding_id"] == name)["evidence_chain"][-1]
            diff = f"@@ -{step['line_start']} +{step['line_start']} @@\n-{step['code_snippet']}\n+    refuser_si_interdit()"
            return [("submit_artifact", {"artifact_type": "verification_record", "payload": dict(
                finding_id=name, verification_tier="tier_c_static", verification_status="confirmed",
                remediation_guide="Contrôler la valeur.", fix_diff=diff)})]
        return [("submit_artifact", {"artifact_type": "critic_review", "payload": dict(
            finding_id=name, verdict="accepted", confidence=0.9, reasoning="Rien ne protège cette page.")})]
    return respond


def test_neighbours_follow_calls_both_ways(tmp_path):
    files = {
        "compte.py": "def supprimer(x):\n    return journal.noter(x)\n\ndef lire(x):\n    return x\n",
        "journal.py": "def noter(x):\n    return x\n",
        "admin.py": "from compte import supprimer\n\ndef page():\n    return supprimer(1)\n",
        "public.py": "from compte import supprimer\n\ndef ouvrir():\n    return supprimer(2)\n",
        "loin.py": "def rien():\n    return 0\n",
    }
    with CodeIndex(write(tmp_path / "x", files)) as index:
        index.build()
        # public.py est nouveau : le code ancien qu'il rend accessible doit être relu.
        assert index.neighbours({"public.py"}) == ["compte.py"]
        assert {"admin.py", "public.py"} <= set(index.neighbours({"compte.py"}))
        assert "loin.py" not in index.neighbours({"compte.py", "public.py"})
        # Seule lire() a changé : ceux qui appellent supprimer() ne sont pas concernés.
        assert index.neighbours({"compte.py"}, {"compte.py": {"changed": ["lire"]}}) == []


async def test_new_flaws_are_found_and_old_ones_not_repeated(shop):
    seen = []
    known = dict(flaw("solde", "Solde visible", "idor", ("routes/export.py", 25, "export_ancien", '    return lire(request.args["fichier"])')),
                 vulnerability_type="path_traversal", cwe_id="CWE-22", symbol_name="lire", line_start=9, line_end=9)
    known["evidence_chain"] = [dict(step=n, role=r, file_path="routes/export.py", line_start=9, line_end=9, symbol="lire",
                                    code_snippet='    with open(config.DOSSIER + "/" + nom) as fichier:', explanation="x")
                               for n, r in enumerate(("source", "sink"), 1)]
    shop.ai.use(good_agent, auditor([known], seen))
    review = await checked(shop, mode="both")
    assert review["status"] == "completed", review["error_message"]
    assert {f["title"] for f in review["new_findings"]} == {"Montant négatif accepté", "N'importe qui change le titulaire d'un compte"}
    assert review["counts"]["new"] == 2 and verdicts(review)["path"] == "still_present"
    async with shop.sessions() as db:
        task = await db.get(AgentTask, review["audit_task_id"])
        assert (task.status, task.error_message) == ("completed", None)
        assert task.token_budget is None and task.timeout_seconds is None  # pas de plafond caché
        assert len(list(await db.scalars(select(AgentFinding).where(AgentFinding.task_id == task.id)))) == 3
        assert len((await db.get(FixReview, review["id"])).known_findings) == 1
    # Seuls le code changé et ses voisins sont distribués aux agents, avec ce qui a changé.
    slices = [task for task in seen if "slice" in task]
    audited = {path for task in slices for path in task["slice"]["target_files"]}
    plan = next(task for task in seen if "languages" in task)["follow_up"]
    assert [r["label"] for r in plan["new_endpoints"]] == ["/support/titulaire", "/virement"]
    # produits.py n'a pas changé mais appelle chercher(), qui a changé. Les autres routes restent dehors.
    assert plan["unchanged_neighbours"] == ["routes/produits.py"]
    assert audited == {"routes/virement.py", "routes/support.py", "securite.py", "depot.py", "app.py", "config.py",
                       "routes/export.py", "static/avis.js", "routes/produits.py"}
    assert plan["removed_endpoints"][0]["label"] == "/ping"


async def test_new_code_only(shop):
    service = shop.ai.use(good_agent, auditor())
    review = await checked(shop, mode="new")
    assert review["counts"]["new"] == 2 and review["counts"]["unchecked"] == 8
    assert {i["status"] for i in review["items"]} == {"skipped"}
    assert not any("hints" in json.dumps(task) for _, task, _, _ in service.tasks)


async def test_a_fixed_flaw_found_again_becomes_a_doubt(shop):
    again = dict(flaw("sql", "Injection", "sql_injection", ("depot.py", 10, "chercher", '    return db.execute(requete, {"nom": nom}).fetchall()')),
                 cwe_id="CWE-89")
    shop.ai.use(good_agent, auditor([again]))
    review = await checked(shop, mode="both")
    item = next(i for i in review["items"] if TITLES[i["title"]] == "sql")
    assert item["final_verdict"] == "needs_review" and "found_again" in item["notes"]


async def test_fixes_only_version_has_little_to_audit(shop):
    await shop.upload({**V1, "depot.py": V2["depot.py"]})
    review = await create(shop)
    assert review["changes"]["routes_added"] == [] and review["changes"]["modified"] == ["depot.py"]
    shop.ai.use(lambda task, turn, messages: [("submit_artifact", {"finding_id": f["finding_id"], "verdict": "needs_review", "reasoning": "?"})
                                              for f in task["findings"]], auditor())
    await shop.call("POST", f"/{review['id']}/start", json={"mode": "both"})
    review = await shop.call("GET", f"/{review['id']}")
    assert review["status"] == "completed" and review["new_findings"] == []


async def test_audit_of_new_code_that_fails_keeps_the_fixes_and_resumes(shop):
    def down(task, turn, messages):
        raise ValueError("modèle introuvable")

    shop.ai.use(good_agent, down)
    review = await checked(shop, mode="both")
    assert review["warnings"] == ["new_code_incomplete"] and review["counts"]["unchecked"] == 0
    service = shop.ai.use(good_agent, auditor())
    await shop.call("POST", f"/{review['id']}/resume")
    review = await shop.call("GET", f"/{review['id']}")
    assert review["status"] == "completed", review["error_message"]
    assert review["warnings"] == [] and review["counts"]["new"] == 2 and not any("hints" in json.dumps(task) for _, task, _, _ in service.tasks)


async def test_third_version_follows_the_new_flaws_too(shop):
    shop.ai.use(good_agent, auditor())
    second = await checked(shop, mode="both")
    await shop.upload({**V2, "routes/virement.py": V2["routes/virement.py"].replace(
        'float(request.form["montant"])', 'float(request.form["montant"])\n    if montant <= 0:\n        return "refuse", 400')})
    third = await shop.call("POST", "/", json={"project_id": "shop", "base_review_id": second["id"]}, status=201)
    third = await shop.call("GET", f"/{third['id']}")
    assert third["counts"]["total"] == 10 and third["changes"]["modified"] == ["routes/virement.py"]


def test_focus_skips_what_agents_cannot_read(tmp_path):
    base = build_manifest(write(tmp_path / "a", V1))
    now = build_manifest(write(tmp_path / "b", {**V1, "logo.png": "x", "NOTES.md": "y", "Dockerfile": "FROM x\n", ".env.example": "A=1\n", "z.py": "a = 1\n"}))
    assert set(focus_files(compare(base, now))) == {"Dockerfile", ".env.example", "z.py"}


async def test_every_audit_keeps_its_fingerprints_for_next_time(shop):
    from app.services.audit_engine.persistence import run_v2_task_worker
    from app.services.fix_tracking.manifest import load_manifest

    shop.ai.use(good_agent, auditor())
    async with shop.sessions() as db:
        db.add(AgentTask(id="normal", project_id="shop", created_by="owner", status="pending", engine_version="v2", max_concurrency=2))
        await db.commit()
    await run_v2_task_worker("normal", shop.sessions)
    async with shop.sessions() as db:
        assert (await db.get(AgentTask, "normal")).status == "completed"
        manifest = await load_manifest(db, "normal")
    assert manifest["files"].keys() == V1.keys() and manifest["routes"]["routes/produits.py"][0][0] == "/produits"


async def test_deleting_a_user_who_ran_a_review(shop, rbac_client):
    from app.core.security import create_access_token

    await shop.upload(V2)
    review = await shop.call("POST", "/", json={"project_id": "shop", "base_task_id": "audit-v1"}, user="member", status=201)
    admin = {"Authorization": f"Bearer {create_access_token('system_admin')}"}
    assert (await rbac_client.delete("/users/member", headers=admin)).status_code == 409
    done = await rbac_client.delete("/users/member", params={"reassign_to": "owner"}, headers=admin)
    assert done.status_code == 200, done.text
    assert (await shop.call("GET", f"/{review['id']}"))["id"] == review["id"]




async def test_git_project_reads_the_audited_commit_again(shop, monkeypatch, tmp_path):
    """Projet Git audité avant le suivi : la v1 est relue au commit gardé par l'audit."""
    from app.models import Project

    commit, asked = "a" * 40, []
    async with shop.sessions() as db:
        project = await db.get(Project, "shop")
        project.source_type, project.repository_url, project.repository_type = "repository", "https://github.com/a/b", "github"
        (await db.get(AgentTask, "audit-v1")).audit_plan = {"source_fingerprint": commit}
        await db.commit()

    async def load(project, task_id, *, commit=None, with_fingerprint=False, **options):
        asked.append(commit)
        root = str(write(tmp_path / (commit or "v2"), V1 if commit else V2))
        return (root, "b" * 40) if with_fingerprint else root

    monkeypatch.setattr("app.services.fix_tracking.worker.load_project_workspace", load)
    review = await create(shop, branch_name="v2")
    assert asked == [None, commit] and review["changes"]["known"] and review["branch_name"] == "v2"


async def test_old_commit_of_an_unsupported_or_wrong_repository_is_refused(monkeypatch, public_git_dns):
    from types import SimpleNamespace

    import pytest

    from app.services.audit_engine import workspace_loader

    monkeypatch.setattr(workspace_loader, "validate_git_url", lambda *a: True)
    for url, kind, commit in (("https://git.example.org/a/b", "other", "a" * 40), ("https://github.com/a/b", "github", "main;id")):
        project = SimpleNamespace(id="x", source_type="repository", repository_url=url, repository_type=kind, default_branch="main")
        with pytest.raises(RuntimeError, match="ancienne version"):
            await workspace_loader.load_project_workspace(project, "essai-commit", commit=commit)
    workspace_loader.cleanup_workspace("essai-commit")


async def test_audit_without_sandbox_never_starts_a_container(shop, monkeypatch):
    """Le choix « Aucune sandbox » au lancement : ni conteneur, ni scanner, ni outil d'attaque, et pas d'alerte."""
    from app.models import AgentEvent
    from app.services.audit_engine.agents import orchestrator
    from app.services.audit_engine.persistence import run_v2_task_worker

    started = []
    for level, expected in (("no_sandbox", 0), ("analysis_only", 1)):
        started.clear()
        shop.ai.use(good_agent, auditor())
        monkeypatch.setattr(orchestrator, "PersistentSandbox", lambda spec: started.append(spec) or NoSandbox(spec))
        async with shop.sessions() as db:
            db.add(AgentTask(id=level, project_id="shop", created_by="owner", status="pending", engine_version="v2", verification_level=level, max_concurrency=2))
            await db.commit()
        await run_v2_task_worker(level, shop.sessions)
        async with shop.sessions() as db:
            assert (await db.get(AgentTask, level)).status == "completed"
            warned = [e.message for e in await db.scalars(select(AgentEvent).where(AgentEvent.task_id == level)) if "Sandbox unavailable" in (e.message or "")]
        assert len(started) == expected and len(warned) == expected
        assert not any("sandbox_exec" in tools for _, _, _, tools in shop.ai.service.tasks)


async def test_deep_analysis_refuses_to_run_without_sandbox(shop, rbac_client):
    from app.core.security import create_access_token

    body = {"project_id": "shop", "engine_mode": "deep_joern", "verification_level": "no_sandbox"}
    answer = await rbac_client.post("/agent-tasks/", json=body, headers={"Authorization": f"Bearer {create_access_token('owner')}"})
    assert answer.status_code == 400 and "sandbox" in answer.json()["detail"]
