from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.api.v1.endpoints import agent_tasks, schedules
from app.core.security import create_access_token
from app.models import ScheduledRun
from app.services.planning import runner
from tests.fix_tracking.conftest import ai, rbac_sessions, shop  # noqa: F401
from tests.fix_tracking.test_new_code import auditor
from tests.queues import queue_empty


@pytest.fixture
def plan(shop, monkeypatch):  # noqa: F811
    """La boutique, une horloge que le test avance, et la boucle appelée à la main."""
    monkeypatch.setattr(agent_tasks, "async_session_factory", shop.sessions)
    clock = SimpleNamespace(now=datetime(2030, 3, 4, 9, 0, tzinfo=UTC))  # un lundi
    monkeypatch.setattr(schedules, "_now", lambda: clock.now)
    shop.ai.use(hunt=auditor())

    async def call(method, path, *, user="owner", status=200, **options):
        answer = await shop.client.request(
            method, f"/schedules{path}", headers={"Authorization": f"Bearer {create_access_token(user)}"}, **options)
        assert answer.status_code == status, (path, answer.status_code, answer.text[:500])
        return answer.json()

    async def create(*, user="owner", status=201, **values):
        body = {"project_id": "shop", "start_date": "2030-03-04", "time": "22:00", "timezone": "UTC", **values}
        return await call("POST", "/", json=body, user=user, status=status)

    async def at(*when, wait=True):
        clock.now = datetime(*when, tzinfo=UTC)
        started = await runner.tick(shop.sessions, clock.now)
        if wait:
            await queue_empty()
        return started

    async def runs():
        from sqlalchemy import select
        async with shop.sessions() as db:
            return list(await db.scalars(select(ScheduledRun).order_by(ScheduledRun.planned_at)))

    async def month(user="owner", start=(2030, 3, 1), days=31, **params):
        begin = datetime(*start, tzinfo=UTC)
        return await call("GET", "/calendar", user=user, params={"start": begin.isoformat(), "end": (begin + timedelta(days=days)).isoformat(), **params})

    yield SimpleNamespace(call=call, create=create, at=at, runs=runs, month=month, clock=clock, shop=shop, sessions=shop.sessions)
