import os
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.api.v1.endpoints import fix_reviews
from app.core.security import create_access_token
from app.models import AgentFinding, AgentTask, Project, ProjectMember, User
from app.services import zip_storage
from app.services.audit_engine import persistence
from app.services.audit_engine.agents import orchestrator
from app.services.audit_engine.sandbox import PersistentSandbox
from app.services.fix_tracking import worker

from .faux import FakeAI, LocalSandbox, NoSandbox
from .piege import FLAWS, V1, archive


@pytest.fixture
async def rbac_sessions(tmp_path, monkeypatch):
    """Une vraie base sur disque : les agents écrivent en même temps. FIX_TRACKING_DB choisit PostgreSQL."""
    from sqlalchemy import event, text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.db.base import Base

    monkeypatch.setattr(zip_storage.settings, "ZIP_STORAGE_PATH", str(tmp_path / "zip"))
    url, schema = os.getenv("FIX_TRACKING_DB"), f"t{uuid4().hex[:12]}"
    if url:
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        async with engine.begin() as connection:
            await connection.execute(text(f"CREATE SCHEMA {schema}"))
    else:
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'suivi.db'}", connect_args={"timeout": 30})

        @event.listens_for(engine.sync_engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as db:
        for name in ("owner", "admin", "member", "viewer", "system_admin", "outsider"):
            db.add(User(id=name, email=f"{name}@example.org", full_name=name, hashed_password="x",
                        role="admin" if name == "system_admin" else "member", is_superuser=name == "system_admin"))
        await db.commit()
    yield sessions
    if url:
        async with engine.begin() as connection:
            await connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    await engine.dispose()


@pytest.fixture
def ai(monkeypatch):
    """Remplacer l'IA et la sandbox. `ai.use(...)` change le comportement de l'agent."""
    state = SimpleNamespace(service=None)
    worker_router = worker.SandboxImageRouter

    def use(*args, sandbox=LocalSandbox, **kwargs):
        state.service = FakeAI(*args, **kwargs)
        monkeypatch.setattr(worker, "LLMService", state.service)
        monkeypatch.setattr(persistence, "LLMService", state.service)
        monkeypatch.setattr(worker, "PersistentSandbox", sandbox)
        monkeypatch.setattr(orchestrator, "PersistentSandbox", NoSandbox)
        image = SimpleNamespace(profile="base", image="test", fallback_notice=None)
        for module, real in ((worker, worker_router), (orchestrator, orchestrator.SandboxImageRouter)):
            fake = lambda: SimpleNamespace(route=lambda *a: image)  # noqa: E731
            monkeypatch.setattr(module, "SandboxImageRouter", real if sandbox is PersistentSandbox and module is worker else fake)
        return state.service

    state.use = use
    use()
    monkeypatch.setattr(worker, "_WATCH_SECONDS", 0.05)
    return state


@pytest.fixture
async def shop(rbac_client, rbac_sessions, monkeypatch, ai):
    """La boutique auditée en v1, avant l'arrivée du suivi : aucune empreinte enregistrée."""
    monkeypatch.setattr(fix_reviews, "async_session_factory", rbac_sessions)
    async with rbac_sessions() as db:
        db.add(Project(id="shop", name="Boutique", owner_id="owner", source_type="zip"))
        await db.flush()
        for role in ("admin", "member", "viewer"):
            db.add(ProjectMember(project_id="shop", user_id=role, role=role, permissions="{}"))
        db.add(AgentTask(id="audit-v1", project_id="shop", created_by="owner", status="completed", engine_version="v2", audit_plan={}))
        await db.flush()
        for key, flaw in FLAWS.items():
            db.add(AgentFinding(id=f"f-{key}", task_id="audit-v1", **flaw))
        db.add(AgentFinding(id="f-faux", task_id="audit-v1", title="Faux positif", severity="high", vulnerability_type="xss",
                            critic_verdict="rejected_fp"))
        await db.commit()

    async def call(method, path, *, user="owner", status=200, **options):
        response = await rbac_client.request(
            method, f"/fix-reviews{path}", headers={"Authorization": f"Bearer {create_access_token(user)}"}, **options)
        assert response.status_code == status, (path, response.status_code, response.text[:600])
        return response.json() if "json" in response.headers.get("content-type", "") else response

    async def upload(files, folder="", *, raw=None, status=200):
        response = await rbac_client.post(
            "/projects/shop/zip", files={"file": ("boutique.zip", raw or archive(files, folder))},
            headers={"Authorization": f"Bearer {create_access_token('owner')}"})
        assert response.status_code == status, response.text[:400]

    async def audited(files, folder=""):
        """Le ZIP actuel est celui que l'audit de la v1 a lu."""
        await upload(files, folder)
        async with zip_storage.open_project_zip("shop", "owner") as current:
            digest = worker._digest(current)
        async with rbac_sessions() as db:
            (await db.get(AgentTask, "audit-v1")).audit_plan = {"source_fingerprint": digest}
            await db.commit()

    await audited(V1, "boutique-1.0/")
    return SimpleNamespace(call=call, upload=upload, audited=audited, sessions=rbac_sessions, client=rbac_client, ai=ai)
