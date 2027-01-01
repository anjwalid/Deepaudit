"""La boucle : lancer à l'heure, une seule fois, un par un, et dire pourquoi quand rien ne part."""

import asyncio
import os
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from app.api.v1.endpoints import agent_tasks
from app.models import (
    AgentTask,
    AuditSchedule,
    FixReview,
    Project,
    ProjectMember,
    QueueTicket,
    ScheduledRun,
    User,
)
from app.services import load, work_queue
from app.services.audit_engine import persistence
from app.services.audit_engine.agents import orchestrator
from app.services.planning import runner
from tests.fix_tracking.faux import LocalSandbox
from tests.fix_tracking.piege import V1, V2
from tests.fix_tracking.test_new_code import auditor
from tests.queues import queue_empty


async def audits(plan):
    async with plan.sessions() as db:
        return list(await db.scalars(select(AgentTask).where(AgentTask.id != "audit-v1").order_by(AgentTask.created_at)))


async def test_one_audit_starts_at_its_time_with_its_choices(plan):
    await plan.create(options={"verification_level": "no_sandbox", "token_budget": 5_000_000})
    assert await plan.at(2030, 3, 4, 21, 59) == [] and await plan.runs() == []
    await plan.at(2030, 3, 4, 22, 0)
    [run], [task] = await plan.runs(), await audits(plan)
    assert (run.status, run.reason, run.task_id) == ("done", None, task.id)
    assert (task.status, task.verification_level, task.token_budget, task.created_by) == ("completed", "no_sandbox", 5_000_000, "owner")
    # Terminé pour toujours : rien ne repart ensuite.
    assert await plan.at(2030, 3, 5, 22, 0) == [] and len(await audits(plan)) == 1


async def test_two_servers_start_it_only_once(plan):
    await plan.create()
    now = datetime(2030, 3, 4, 22, 0, tzinfo=UTC)
    first, second = await asyncio.gather(runner.tick(plan.sessions, now), runner.tick(plan.sessions, now), return_exceptions=True)
    started = [work for result in (first, second) if isinstance(result, list) for work in result]
    for work in started:
        await work
    assert len(started) == 1 and len(await plan.runs()) == 1 and len(await audits(plan)) == 1


@pytest.mark.parametrize(("hour", "status"), [(3, "done"), (4, "done"), (5, "missed")])
async def test_server_off_at_the_planned_time(plan, hour, status):
    await plan.create()
    await plan.at(2030, 3, 5, hour, 0 if hour < 5 else 1)
    [run] = await plan.runs()
    assert run.status == status
    if status == "missed":
        assert "éteint" in run.reason and not await audits(plan)
        await plan.call("PUT", f"/runs/{run.id}/launch", user="viewer", status=403)
        await plan.call("PUT", f"/runs/{run.id}/launch")
        await plan.at(2030, 3, 5, hour, 5)
        assert (await plan.runs())[0].status == "done" and len(await audits(plan)) == 1
        await plan.call("PUT", f"/runs/{run.id}/launch", status=409)


async def test_a_long_stop_does_not_start_ten_audits(plan):
    await plan.create(repeat="daily")
    await plan.at(2030, 3, 12, 8, 0)
    [run] = await plan.runs()
    assert run.status == "missed" and runner.aware(run.planned_at).day == 11
    async with plan.sessions() as db:
        assert runner.aware((await db.scalar(select(AuditSchedule))).next_run_at) == datetime(2030, 3, 12, 22, tzinfo=UTC)


async def second_project(plan, **values):
    from tests.fix_tracking.piege import archive

    async with plan.sessions() as db:
        db.add(Project(id="cards", name="Cartes", owner_id="owner", source_type="zip", **values))
        await db.commit()
    from app.core.security import create_access_token

    answer = await plan.shop.client.post("/projects/cards/zip", files={"file": ("b.zip", archive(V1, ""))},
                                         headers={"Authorization": f"Bearer {create_access_token('owner')}"})
    assert answer.status_code == 200


async def test_one_by_one_then_more_when_the_admin_allows_it(plan, monkeypatch):
    await second_project(plan)
    await plan.create()
    await plan.create(project_id="cards")
    started = await plan.at(2030, 3, 4, 22, 0, wait=False)
    assert len(started) == 1 and [run.status for run in await plan.runs()].count("waiting") == 1
    await queue_empty()  # le deuxième part dès que le premier finit
    assert {run.status for run in await plan.runs()} == {"done"}

    async with plan.sessions() as db:
        (await load.row(db)).audits_per_person = 2
        await db.commit()
    plan.clock.now = datetime(2030, 3, 5, 9, 0, tzinfo=UTC)
    await plan.create(start_date="2030-03-05")
    await plan.create(start_date="2030-03-05", project_id="cards")
    assert len(await plan.at(2030, 3, 5, 22, 0)) == 2


async def test_it_waits_while_the_same_project_is_being_audited(plan):
    await plan.create()
    async with plan.sessions() as db:
        db.add(AgentTask(id="manual", project_id="shop", created_by="owner", status="running", engine_version="v2"))
        await db.commit()
    assert await plan.at(2030, 3, 4, 22, 0) == []
    assert [run.status for run in await plan.runs()] == ["waiting"]
    async with plan.sessions() as db:
        (await db.get(AgentTask, "manual")).status = "completed"
        await db.commit()
    await plan.at(2030, 3, 4, 22, 30)
    assert [run.status for run in await plan.runs()] == ["done"]


async def test_repeated_audit_is_skipped_when_nothing_changed(plan):
    await plan.create(repeat="daily")
    await plan.at(2030, 3, 4, 22, 0)
    [first] = await plan.runs()
    assert (first.status, first.reason) == ("skipped", runner.UNCHANGED) and not plan.shop.ai.service.tasks  # aucune IA
    await plan.shop.upload(V2)
    await plan.at(2030, 3, 5, 22, 0)
    await plan.at(2030, 3, 6, 22, 0)
    assert [run.status for run in await plan.runs()] == ["skipped", "done", "skipped"] and len(await audits(plan)) == 1
    # « Lancer maintenant » le fait quand même.
    await plan.call("PUT", f"/runs/{first.id}/launch")
    await plan.at(2030, 3, 6, 23, 0)
    assert len(await audits(plan)) == 2


async def test_repeated_follow_up_goes_from_version_to_version(plan):
    await plan.create(repeat="daily", kind="follow_up", options={"verification_level": "analysis_only"})
    await plan.at(2030, 3, 4, 22, 0)
    async with plan.sessions() as db:
        assert await db.scalar(select(func.count(FixReview.id))) == 0
    await plan.shop.upload(V2)
    await plan.at(2030, 3, 5, 22, 0)
    runs = await plan.runs()
    assert [(run.status, run.reason) for run in runs] == [("skipped", runner.UNCHANGED), ("done", None)]
    async with plan.sessions() as db:
        review = await db.get(FixReview, runs[1].review_id)
        assert (review.status, review.mode, review.base_task_id, review.sandbox_scope) == ("completed", "both", "audit-v1", "none")
    await plan.at(2030, 3, 6, 22, 0)
    assert (await plan.runs())[-1].status == "skipped"
    await plan.shop.upload(V1)
    plan.shop.ai.use(hunt=auditor())
    await plan.at(2030, 3, 7, 22, 0)
    async with plan.sessions() as db:
        latest = await db.get(FixReview, (await plan.runs())[-1].review_id)
    assert latest.base_review_id == review.id


async def test_first_follow_up_of_a_new_project_is_a_full_audit(plan):
    await second_project(plan)
    await plan.create(project_id="cards", kind="follow_up", repeat="daily")
    await plan.at(2030, 3, 4, 22, 0)
    [run] = await plan.runs()
    assert run.status == "done" and run.task_id and not run.review_id


@pytest.mark.parametrize("trouble", ["rights", "account", "trash"])
async def test_lost_rights_stop_the_planning_and_say_why(plan, trouble):
    await plan.create(user="member", repeat="daily")
    async with plan.sessions() as db:
        if trouble == "rights":
            await db.delete(await db.scalar(select(ProjectMember).where(ProjectMember.user_id == "member")))
        elif trouble == "account":
            (await db.get(User, "member")).is_active = False
        else:
            (await db.get(Project, "shop")).is_active = False
        await db.commit()
    await plan.at(2030, 3, 4, 22, 0)
    [run] = await plan.runs()
    async with plan.sessions() as db:
        schedule = await db.scalar(select(AuditSchedule))
    assert run.status == "failed" and run.reason == schedule.stop_reason and not schedule.enabled and schedule.next_run_at is None
    assert not await audits(plan)
    assert await plan.at(2030, 3, 5, 22, 0) == []


async def test_a_failed_audit_says_why_and_does_not_block_the_next(plan, monkeypatch):
    def broken(**_):
        raise RuntimeError("modèle injoignable")

    await plan.create()
    monkeypatch.setattr(persistence, "LLMService", broken)
    await plan.at(2030, 3, 4, 22, 0)
    [run] = await plan.runs()
    assert run.status == "failed" and run.reason
    plan.shop.ai.use(hunt=auditor())
    await plan.create(start_date="2030-03-05")
    await plan.at(2030, 3, 5, 22, 0)
    assert (await plan.runs())[-1].status == "done"


async def test_missing_code_is_explained(plan):
    async with plan.sessions() as db:
        db.add(Project(id="empty", name="Vide", owner_id="owner", source_type="zip"))
        await db.commit()
    await plan.create(project_id="empty")
    await plan.at(2030, 3, 4, 22, 0)
    [run] = await plan.runs()
    assert run.status == "failed" and run.reason


@pytest.mark.skipif(not os.getenv("FIX_TRACKING_DB"), reason="aiosqlite garde le verrou d'une écriture annulée en route ; PostgreSQL l'annule")
@pytest.mark.parametrize("kind", ["audit", "follow_up"])
async def test_maximum_duration_stops_and_keeps_the_work(plan, monkeypatch, kind):
    async def slow(*_):
        await asyncio.sleep(30)

    await plan.create(kind=kind, options={"max_minutes": 7})
    await plan.shop.upload(V2)
    plan.shop.ai.use(slow, slow)
    monkeypatch.setattr(runner, "MINUTE", 0.2)
    await plan.at(2030, 3, 4, 22, 0)
    [run] = await plan.runs()
    assert run.status == "failed" and "Durée maximale" in run.reason
    async with plan.sessions() as db:
        work = await db.get(AgentTask, run.task_id) if kind == "audit" else await db.get(FixReview, run.review_id)
    assert work.status == "cancelled"


async def test_restart_during_an_audit_frees_the_queue(plan):
    await plan.create()
    async with plan.sessions() as db:
        db.add(ScheduledRun(id="lost", project_id="shop", created_by="owner", kind="audit", planned_at=datetime(2030, 3, 3, tzinfo=UTC),
                            status="running", owner={"worker_instance": 12345, "worker_pid": os.getpid()}))
        await db.commit()
    await plan.at(2030, 3, 4, 22, 0)
    lost, run = await plan.runs()
    assert lost.status == "failed" and "redémarrage" in lost.reason and run.status == "done"


async def test_the_loop_survives_a_database_problem(monkeypatch):
    calls = []

    async def tick():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("base injoignable")

    monkeypatch.setattr(runner, "tick", tick)
    monkeypatch.setattr(runner, "EVERY_SECONDS", 0.01)
    loop = asyncio.create_task(runner.background_loop())
    await asyncio.sleep(0.1)
    loop.cancel()
    assert len(calls) > 2



@pytest.mark.parametrize("source", ["planning", "manual"])
@pytest.mark.parametrize(("level", "containers", "attacks"), [("sandbox", 1, True), ("analysis_only", 1, False), ("no_sandbox", 0, False)])
async def test_attacks_are_only_possible_when_asked(plan, monkeypatch, source, level, containers, attacks):
    """La sandbox marche, et pourtant aucun outil d'attaque n'est donné à l'IA quand la personne a répondu non."""
    started = []
    await plan.shop.upload(V2)  # cette version contient deux failles que la fausse IA trouve
    monkeypatch.setattr(orchestrator, "PersistentSandbox", lambda spec: started.append(spec) or LocalSandbox(spec))
    if source == "planning":
        await plan.create(options={"verification_level": level})
        await plan.at(2030, 3, 4, 22, 0)
    else:
        async with plan.sessions() as db:
            request = agent_tasks.AgentTaskCreate(project_id="shop", verification_level=level)
            task = await agent_tasks.add_agent_task(db, await db.get(Project, "shop"), request, await db.get(User, "owner"))
        await agent_tasks._execute_agent_task(task.id)
    [audit] = await audits(plan)
    assert (audit.status, audit.verification_level, len(started)) == ("completed", level, containers)
    offered = {name for _, _, _, tools in plan.shop.ai.service.tasks for name in tools}
    checked = [task for _, task, _, _ in plan.shop.ai.service.tasks if "sandbox_available" in task and task.get("finding_ids")]
    assert checked and all(task["sandbox_available"] is attacks for task in checked)  # la vérification a lieu dans tous les cas
    assert bool(offered & {"sandbox_exec", "sandbox_http"}) is attacks


async def test_a_planned_audit_cut_by_an_outage_resumes_the_same_audit(plan, monkeypatch, model_answers):
    calls = []

    async def execute(task_id, **options):
        calls.append((task_id, options))
        model_answers.problem = "connexion refusée" if len(calls) == 1 else None
        async with plan.sessions() as db:
            task = await db.get(AgentTask, task_id)
            task.status, task.error_message = ("failed", "connexion refusée") if len(calls) == 1 else ("completed", None)
            await db.commit()

    monkeypatch.setattr(agent_tasks, "_execute_agent_task", execute)
    await plan.shop.upload(V2)
    await plan.create()
    await plan.at(2030, 3, 4, 22, 0)
    [run] = await plan.runs()
    assert run.status == "waiting" and "reprendra" in run.reason
    model_answers.problem = None
    await plan.at(2030, 3, 4, 22, 10)
    [run] = await plan.runs()
    assert run.status == "done" and run.reason is None
    assert calls == [(run.task_id, {}), (run.task_id, {"resume": True})]


async def test_a_removed_launch_leaves_the_queue(plan, model_answers):
    model_answers.problem = "connexion refusée"
    await plan.create()
    await plan.at(2030, 3, 4, 22, 0)
    [run] = await plan.runs()
    assert run.status == "waiting"
    await plan.call("DELETE", f"/runs/{run.id}")
    async with plan.sessions() as db:
        assert await db.scalar(select(func.count(QueueTicket.id))) == 0


@pytest.mark.skipif(not os.getenv("FIX_TRACKING_DB"), reason="SQLite n'a pas de verrou entre serveurs")
async def test_two_servers_never_exceed_the_limit(plan, monkeypatch):
    """Dix audits de dix personnes, deux serveurs qui regardent la file en même temps."""
    running, most = 0, 0

    async def execute(task_id, **_):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.02)
        running -= 1
        async with plan.sessions() as db:
            (await db.get(AgentTask, task_id)).status = "completed"
            await db.commit()

    monkeypatch.setattr(agent_tasks, "_execute_agent_task", execute)
    async with plan.sessions() as db:
        for number in range(10):
            name = f"many-{number}"
            db.add(User(id=name, email=f"{name}@example.org", hashed_password="x", role="member"))
            await db.flush()
            db.add(AgentTask(id=name, project_id="shop", created_by=name, status="pending", engine_version="v2"))
            await work_queue.enqueue(db, "audit", name, project_id="shop", user_id=name)
        await db.commit()
    await asyncio.gather(*(work_queue.start_waiting(plan.sessions) for _ in range(4)))
    await queue_empty()
    async with plan.sessions() as db:
        assert await db.scalar(select(func.count(QueueTicket.id))) == 0
    assert most <= 2
