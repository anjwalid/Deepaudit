"""Quotas par compte, recherche de membres et inscription pour l'hébergement public."""

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1.endpoints import agent_tasks, members
from app.api.v1.endpoints.auth import RegisterRequest
from app.core.security import create_access_token
from app.models import AgentTask, Project, User
from app.services import quotas, scanner


def auth(user):
    return {"Authorization": f"Bearer {create_access_token(user)}"}


@pytest.fixture
async def project(rbac_sessions, monkeypatch):
    async def no_run(*args, **kwargs):
        return None

    monkeypatch.setattr(agent_tasks, "_execute_agent_task", no_run)
    async with rbac_sessions() as db:
        for owner in ("owner", "system_admin"):
            db.add(Project(id=f"p-{owner}", name="p", owner_id=owner, source_type="zip"))
        await db.commit()


async def launch(client, user="owner", **body):
    return await client.post(
        "/agent-tasks/", json={"project_id": f"p-{user}", **body}, headers=auth(user)
    )


async def test_monthly_quota_survives_task_deletion(
    rbac_client, rbac_sessions, project, monkeypatch
):
    monkeypatch.setattr(quotas.settings, "QUOTA_AUDITS_PER_MONTH", 1)
    first = await launch(rbac_client)
    assert first.status_code == 200, first.text
    async with rbac_sessions() as db:
        await db.delete(await db.get(AgentTask, first.json()["id"]))
        await db.commit()
    assert (await launch(rbac_client)).status_code == 429
    usage = (await rbac_client.get("/users/me/usage", headers=auth("owner"))).json()
    assert usage["audits"] == {"used": 1, "limit": 1}


async def test_concurrency_limit_and_token_cap(rbac_client, project, monkeypatch):
    monkeypatch.setattr(quotas.settings, "QUOTA_CONCURRENT_AUDITS", 1)
    monkeypatch.setattr(quotas.settings, "QUOTA_TOKENS_PER_AUDIT", 5000)
    first = await launch(rbac_client, token_budget=999_999)
    assert first.json()["token_budget"] == 5000
    assert (await launch(rbac_client)).status_code == 429


async def test_admin_is_exempt(rbac_client, project, monkeypatch):
    monkeypatch.setattr(quotas.settings, "QUOTA_AUDITS_PER_MONTH", 1)
    monkeypatch.setattr(quotas.settings, "QUOTA_CONCURRENT_AUDITS", 1)
    for _ in range(3):
        assert (await launch(rbac_client, "system_admin")).status_code == 200


async def test_instant_quota_is_separate(rbac_sessions, monkeypatch):
    monkeypatch.setattr(quotas.settings, "QUOTA_INSTANT_PER_MONTH", 1)
    async with rbac_sessions() as db:
        user = await db.get(User, "owner")
        await quotas.consume(db, user, quotas.INSTANT)
        await db.commit()
        await quotas.consume(db, user, quotas.AUDIT)
        with pytest.raises(HTTPException) as error:
            await quotas.consume(db, user, quotas.INSTANT)
    assert error.value.status_code == 429


async def test_member_search_does_not_expose_other_customers(rbac_client, project, monkeypatch):
    monkeypatch.setattr(members.settings, "MEMBER_SEARCH_EXACT_EMAIL", True)
    url = "/projects/p-owner/member-candidates?q="
    assert (await rbac_client.get(url + "example", headers=auth("owner"))).json() == []
    found = (await rbac_client.get(url + "Member@example.org", headers=auth("owner"))).json()
    assert [item["id"] for item in found] == ["member"]


def test_file_quota(monkeypatch):
    monkeypatch.setattr(scanner.settings, "QUOTA_FILES_PER_SCAN", 2)
    scanner.check_file_quota(2)
    with pytest.raises(scanner.ScanInputError):
        scanner.check_file_quota(3)


def test_registration_rejects_short_password():
    with pytest.raises(ValidationError):
        RegisterRequest(email="a@example.org", password="court", full_name="A")
