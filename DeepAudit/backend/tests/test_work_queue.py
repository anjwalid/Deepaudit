"""La file commune : combien partent, qui passe d'abord, et ce qui se passe quand le modèle ou le serveur tombe."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.api.v1.endpoints import agent_tasks, ai_model, projects, scan
from app.core import security
from app.core.config import settings
from app.main import recover_interrupted_v2_tasks
from app.models import AdminEvent, AgentTask, AuditTask, Project, QueueTicket, UserConfig
from app.services import load, shared_model, work_queue
from app.services.llm.connection_test import ConnectionTest
from tests.queues import queue_empty

PEOPLE = ("owner", "member", "system_admin")


@pytest.fixture
async def queue(rbac_client, rbac_sessions, monkeypatch, model_answers):
    """Des audits qui durent jusqu'à ce que le test les termine."""
    running: dict[str, asyncio.Event] = {}
    calls: list[tuple[str, dict]] = []
    outcome: dict[str, str] = {}

    async def execute(task_id, **options):
        calls.append((task_id, options))
        running[task_id] = asyncio.Event()
        async with rbac_sessions() as db:
            (await db.get(AgentTask, task_id)).status = "running"
            await db.commit()
        await running[task_id].wait()
        del running[task_id]
        async with rbac_sessions() as db:
            (await db.get(AgentTask, task_id)).status = outcome.get(task_id, "completed")
            await db.commit()

    async def start_only():
        await work_queue.start_waiting(rbac_sessions)

    monkeypatch.setattr(agent_tasks, "_execute_agent_task", execute)
    monkeypatch.setattr(work_queue, "run_waiting", start_only)  # sinon la requête attendrait la fin de l'audit
    async with rbac_sessions() as db:
        db.add_all(Project(id=f"p-{person}", name=f"Projet {person}", owner_id=person, source_type="zip") for person in PEOPLE)
        await db.commit()

    async def call(method, path, user="system_admin", status=200, **options):
        headers = {"Authorization": f"Bearer {security.create_access_token(user)}"}
        answer = await rbac_client.request(method, path, headers=headers, **options)
        assert answer.status_code == status, answer.text
        return answer.json()

    async def launch(user="owner", status=200, **body):
        return (await call("POST", "/agent-tasks/", user, status, json={"project_id": f"p-{user}", **body})).get("id")

    async def finish(task_id, status="completed"):
        outcome[task_id] = status
        running[task_id].set()
        while task_id in running:
            await asyncio.sleep(0.005)
        await asyncio.sleep(0.15)  # fermer le billet, puis faire partir le suivant

    async def place(task_id, user="system_admin"):
        return (await call("GET", f"/agent-tasks/{task_id}", user))["queue"]

    async def limits(**values):
        body = {"parallel_audits": 2, "audits_per_person": 1, "agents_per_audit": 6, "scan_requests": 3, "scan_gap_ms": 0, **values}
        return await call("PUT", "/load", json=body)

    yield SimpleNamespace(call=call, launch=launch, finish=finish, place=place, limits=limits, running=running, calls=calls,
                          sessions=rbac_sessions, model=model_answers)
    for event in list(running.values()):
        event.set()
    while work_queue._tasks:
        for event in list(running.values()):
            event.set()
        await asyncio.sleep(0.01)


async def test_the_limits_decide_who_starts_and_the_next_one_follows(queue):
    first, second = await queue.launch(), await queue.launch()
    other, late = await queue.launch("member"), await queue.launch("system_admin")
    await asyncio.sleep(0.05)
    # Deux en tout, un par personne : la deuxième demande d'« owner » laisse passer « member ».
    assert set(queue.running) == {first, other}
    assert (await queue.place(first), await queue.place(second), await queue.place(late)) == (
        None, {"ahead": 0, "model_down": False}, {"ahead": 1, "model_down": False})
    assert (await queue.call("GET", "/load", "member"))["waiting"] == 2

    await queue.finish(other)
    assert set(queue.running) == {first, late}  # « owner » a toujours un audit en cours
    await queue.finish(first)
    assert set(queue.running) == {second, late}


async def test_only_an_administrator_changes_the_limits(queue):
    body = {"parallel_audits": 3, "audits_per_person": None, "agents_per_audit": 2, "scan_requests": 4, "scan_gap_ms": 500}
    await queue.call("PUT", "/load", "owner", 403, json=body)
    await queue.call("GET", "/load/queue", "owner", 403)
    for wrong in ({"parallel_audits": 0}, {"parallel_audits": 17}, {"agents_per_audit": 0}, {"audits_per_person": 0}, {"scan_requests": 0}, {"scan_gap_ms": -1}):
        await queue.call("PUT", "/load", status=422, json={**body, **wrong})

    tasks = [await queue.launch() for _ in range(4)]
    await asyncio.sleep(0.05)
    assert set(queue.running) == {tasks[0]}
    saved = await queue.call("PUT", "/load", json=body)
    await asyncio.sleep(0.05)
    assert (saved["parallel_audits"], saved["audits_per_person"]) == (3, None) and set(queue.running) == set(tasks[:3])
    # Baisser la limite n'arrête rien.
    await queue.limits(parallel_audits=1)
    assert set(queue.running) == set(tasks[:3])
    await queue.finish(tasks[0])
    assert set(queue.running) == set(tasks[1:3])
    async with queue.sessions() as db:
        assert await db.scalar(select(AdminEvent.detail).where(AdminEvent.action == "load.update").limit(1)) == "3 / ∞ / 2 / 4 / 500 ms"


async def test_agents_are_capped_by_the_administrator(queue):
    await queue.limits(agents_per_audit=3)
    task = await queue.launch(max_concurrency=12)
    assert (await queue.call("GET", f"/agent-tasks/{task}"))["max_concurrency"] == 3


async def test_an_administrator_moves_an_audit_to_the_front(queue):
    await queue.limits(parallel_audits=1)
    await queue.launch()
    waiting, urgent = await queue.launch("member"), await queue.launch("system_admin")
    items = (await queue.call("GET", "/load/queue"))["items"]
    assert [(item["person"], item["started_at"] is None) for item in items] == [("owner", False), ("member", True), ("system_admin", True)]
    await queue.call("POST", f"/load/queue/{items[2]['id']}/first", "member", 403)
    moved = (await queue.call("POST", f"/load/queue/{items[2]['id']}/first"))["items"]
    assert [item["work_id"] for item in moved[1:]] == [urgent, waiting]
    await queue.call("POST", f"/load/queue/{items[0]['id']}/first", status=409)  # déjà parti


async def test_a_waiting_audit_can_be_stopped_or_deleted(queue):
    await queue.limits(parallel_audits=1)
    await queue.launch()
    stopped, deleted, kept = await queue.launch(), await queue.launch("member"), await queue.launch("system_admin")
    await queue.call("POST", f"/agent-tasks/{stopped}/cancel", "owner")
    await queue.call("DELETE", f"/agent-tasks/{deleted}", "member")
    assert await queue.place(kept) == {"ahead": 0, "model_down": False}
    assert (await queue.call("GET", f"/agent-tasks/{stopped}"))["status"] == "cancelled"


async def test_nobody_fills_the_queue_alone(queue):
    for _ in range(1 + work_queue.MAX_WAITING_PER_PERSON):
        await queue.launch()
    await queue.launch(status=429)
    await queue.launch("member")


async def test_nothing_starts_while_the_model_is_down(queue, rbac_sessions):
    queue.model.problem = "connexion refusée"
    task = await queue.launch()
    assert not queue.running and await queue.place(task, "owner") == {"ahead": 0, "model_down": True}
    state = await queue.call("GET", "/load/queue")
    assert state["model_problem"] == "connexion refusée" and state["model_down_since"]
    assert "connexion" not in str(await queue.call("GET", "/load", "owner"))  # le détail est pour l'administrateur

    now = datetime.now(UTC)
    asked = queue.model.asked
    await work_queue.start_waiting(rbac_sessions, now + timedelta(minutes=2))
    assert queue.model.asked == asked  # pas plus d'un essai toutes les 5 minutes
    queue.model.problem = None
    await work_queue.start_waiting(rbac_sessions, now + timedelta(minutes=6))
    await asyncio.sleep(0.05)
    assert set(queue.running) == {task} and (await queue.call("GET", "/load"))["model_down_since"] is None


async def test_after_six_hours_the_audit_gives_up_and_says_why(queue, rbac_sessions):
    queue.model.problem = "connexion refusée"
    task = await queue.launch()
    now = datetime.now(UTC)
    await work_queue.start_waiting(rbac_sessions, now + timedelta(hours=5))
    assert (await queue.call("GET", f"/agent-tasks/{task}"))["status"] == "pending"
    await work_queue.start_waiting(rbac_sessions, now + timedelta(hours=6, minutes=1))
    async with rbac_sessions() as db:
        row = await db.get(AgentTask, task)
        assert (row.status, row.error_message) == ("failed", work_queue.GIVEN_UP)
        assert await db.scalar(select(QueueTicket)) is None


async def test_an_audit_cut_by_an_outage_resumes_first(queue, rbac_sessions):
    await queue.limits(parallel_audits=1)
    cut, waiting = await queue.launch(), await queue.launch("member")
    await asyncio.sleep(0.05)
    queue.model.problem = "connexion refusée"
    await queue.finish(cut, "failed")
    assert not queue.running and await queue.place(cut) == {"ahead": 0, "model_down": True}
    queue.model.problem = None
    await work_queue.start_waiting(rbac_sessions, datetime.now(UTC) + timedelta(minutes=6))
    await asyncio.sleep(0.05)
    assert queue.calls[-1] == (cut, {"resume": True}) and await queue.place(waiting) == {"ahead": 0, "model_down": False}


async def test_a_failure_with_a_working_model_is_not_retried(queue):
    task = await queue.launch()
    await asyncio.sleep(0.05)
    await queue.finish(task, "failed")
    assert len(queue.calls) == 1 and (await queue.call("GET", f"/agent-tasks/{task}"))["status"] == "failed"


async def test_saving_a_working_model_wakes_the_queue(queue, monkeypatch):
    async def works(config):
        return ConnectionTest(True, "ok", config["llmModel"])

    monkeypatch.setattr(ai_model, "try_model", works)
    queue.model.problem = "clé refusée"
    task = await queue.launch()
    await queue.call("PUT", "/model", json={"llmProvider": "openai", "llmModel": "m", "llmApiKey": "k"})
    await asyncio.sleep(0.05)
    assert set(queue.running) == {task}


async def test_a_restart_keeps_the_queue(queue, rbac_sessions, monkeypatch):
    """Le serveur disparaît : ce qui attendait attend encore, ce qui tournait peut être repris."""
    gone = {"worker_instance": 1, "worker_pid": None}
    old = datetime.now(UTC) - timedelta(hours=1)
    async with rbac_sessions() as db:
        for name, status, started in (("waiting", "pending", None), ("not-begun", "pending", old), ("cut", "running", old)):
            db.add(AgentTask(id=name, project_id="p-owner", created_by="owner", status=status, engine_version="v2",
                             created_at=old, audit_plan=gone if started else None))
            db.add(QueueTicket(kind="audit", work_id=name, project_id="p-owner", user_id="owner", options={},
                               queued_at=old, started_at=started, owner=gone if started else None))
        await db.commit()

    async def dead(*_):
        return False

    monkeypatch.setattr(work_queue, "owner_alive", dead)
    async with rbac_sessions() as db:
        await recover_interrupted_v2_tasks(db)
    async with rbac_sessions() as db:
        statuses = {task.id: task.status for task in await db.scalars(select(AgentTask))}
        tickets = {ticket.work_id: ticket.started_at for ticket in await db.scalars(select(QueueTicket))}
    assert statuses == {"waiting": "pending", "not-begun": "pending", "cut": "failed"}
    assert tickets == {"waiting": None, "not-begun": None}


async def test_the_old_setting_is_the_starting_value(rbac_sessions, monkeypatch):
    async with rbac_sessions() as db:
        start = await load.read(db)
        assert (start.parallel_audits, start.audits_per_person, start.agents_per_audit) == (2, 1, 6)
        monkeypatch.setattr(settings, "QUOTA_CONCURRENT_AUDITS", 3)
        assert (await load.read(db)).audits_per_person == 3


@pytest.mark.parametrize("kind", ["zip_scan", "repository_scan"])
async def test_a_file_scan_uses_the_model_and_the_limits_of_its_start(rbac_sessions, monkeypatch, kind):
    received = {}

    async def scan_zip(task_id, factory, config):
        received.update(config)

    async def scan_repository(project_id, user_id, task_id, factory, config):
        received.update(config)

    monkeypatch.setattr(scan, "process_zip_task", scan_zip)
    monkeypatch.setattr(projects, "scan_then_detect_languages", scan_repository)
    async with rbac_sessions() as db:
        db.add(Project(id="p", name="p", owner_id="owner", source_type="zip"))
        db.add(AuditTask(id="scan", project_id="p", created_by="owner", task_type="repository", status="pending"))
        await work_queue.enqueue(db, kind, "scan", project_id="p", user_id="owner", scan_config={"file_paths": ["a.py"]})
        await shared_model.write(db, {"llmProvider": "openai", "llmModel": "choisi-ensuite", "llmApiKey": "k"}, "admin")
        db.add(UserConfig(user_id="owner", other_config='{"llmConcurrency": 16, "llmGapMs": 0}'))  # ancien réglage personnel : ignoré
        limits = await load.row(db)
        limits.scan_requests, limits.scan_gap_ms = 2, 700
        await db.commit()
    await work_queue.start_waiting(rbac_sessions)
    await queue_empty()
    assert received["llmConfig"]["llmModel"] == "choisi-ensuite" and (received["otherConfig"]["llmConcurrency"], received["otherConfig"]["llmGapMs"]) == (2, 700)
    assert received["scan_config"] == {"file_paths": ["a.py"]}


async def test_a_crash_frees_the_place(rbac_sessions, monkeypatch):
    async def broken(*_, **__):
        raise RuntimeError("disque plein")

    monkeypatch.setattr(agent_tasks, "_execute_agent_task", broken)
    async with rbac_sessions() as db:
        db.add(Project(id="p", name="p", owner_id="owner", source_type="zip"))
        db.add(AgentTask(id="t", project_id="p", created_by="owner", status="pending", engine_version="v2"))
        await work_queue.enqueue(db, "audit", "t", project_id="p", user_id="owner")
        await db.commit()
    await work_queue.start_waiting(rbac_sessions)
    await queue_empty()
    async with rbac_sessions() as db:
        task = await db.get(AgentTask, "t")
        assert (task.status, task.error_message) == ("failed", "disque plein") and await db.scalar(select(QueueTicket)) is None

