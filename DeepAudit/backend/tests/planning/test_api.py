from sqlalchemy import select

from app.models import AgentTask, AuditTask, Project, ProjectMember
from app.services.planning import runner


def dates(events, state="planned"):
    return [event["at"][:10] for event in events if event["state"] == state]


async def test_who_can_plan_see_and_change(plan):
    mine = await plan.create(user="member")
    assert mine["can_edit"] and mine["created_by"] == "member"
    await plan.create(user="viewer", status=403)
    await plan.create(user="outsider", status=403)
    await plan.call("GET", "/", user="outsider", params={"project_id": "shop"}, status=403)
    [seen] = await plan.call("GET", "/", user="viewer", params={"project_id": "shop"})
    assert not seen["can_edit"]
    body = {"start_date": "2030-03-08", "time": "07:30"}
    await plan.call("PATCH", f"/{mine['id']}", user="viewer", json=body, status=403)
    changed = await plan.call("PATCH", f"/{mine['id']}", user="admin", json=body)
    assert changed["next_run_at"].startswith("2030-03-08T07:30")
    other = await plan.create(user="owner")
    await plan.call("POST", f"/{other['id']}/pause", user="member", status=403)
    await plan.call("DELETE", f"/{other['id']}", user="member", status=403)
    await plan.call("DELETE", f"/{mine['id']}", user="member")
    assert len(await plan.call("GET", "/", params={"project_id": "shop"})) == 1


async def test_each_person_sees_only_their_projects(plan):
    async with plan.sessions() as db:
        db.add(Project(id="secret", name="Secret", owner_id="outsider", source_type="zip"))
        await db.commit()
    await plan.create(project_id="secret", user="outsider")
    await plan.create()
    assert {e["project_id"] for e in await plan.month("member") if e["state"] == "planned"} == {"shop"}
    assert {e["project_id"] for e in await plan.month("outsider")} == {"secret"}
    assert {e["project_id"] for e in await plan.month("system_admin") if e["state"] == "planned"} == {"shop", "secret"}
    assert await plan.month("member", project_id="secret") == []
    plan.clock.now = plan.clock.now.replace(hour=10)
    assert [(await plan.call("GET", "/badge", user=user))["today"] for user in ("member", "outsider", "system_admin")] == [1, 1, 2]


async def test_bad_values_are_refused(plan):
    await plan.create(start_date="2030-03-04", time="08:00", status=400)
    for wrong in ({"time": "25:00"}, {"timezone": "Mars/Base"}, {"repeat": "weekly", "weekdays": [9]},
                  {"options": {"max_minutes": 1}}, {"options": {"branch_name": "--upload-pack=x"}}, {"options": {"verification_level": "maybe"}}):
        await plan.create(**wrong, status=422)
    await plan.call("GET", "/calendar", params={"start": "2030-01-01T00:00:00Z", "end": "2030-12-01T00:00:00Z"}, status=400)
    # Répété : le premier départ passé est simplement ignoré.
    assert (await plan.create(time="08:00", repeat="daily"))["next_run_at"].startswith("2030-03-05T08:00")


async def test_move_once_planned_audit(plan):
    once = await plan.create()
    url, at = f"/{once['id']}/move", once["next_run_at"]
    await plan.call("PUT", url, json={"at": at, "to_date": "2030-03-02"}, status=400)
    await plan.call("PUT", url, json={"at": at, "to_date": "2030-03-07"}, user="viewer", status=403)
    moved = await plan.call("PUT", url, json={"at": at, "to_date": "2030-03-07"})
    assert moved["id"] == once["id"] and moved["next_run_at"].startswith("2030-03-07T22:00")
    await plan.call("PUT", url, json={"at": at, "to_date": "2030-03-08"}, status=409)  # le calendrier affiché était ancien
    # « Annuler » : le même déplacement dans l'autre sens.
    back = await plan.call("PUT", url, json={"at": moved["next_run_at"], "to_date": "2030-03-04"})
    assert back["next_run_at"] == at and dates(await plan.month()) == ["2030-03-04"]


async def test_move_one_date_or_all_of_a_repeated_audit(plan):
    weekly = await plan.create(repeat="weekly", weekdays=[0, 3])
    assert dates(await plan.month()) == ["2030-03-04", "2030-03-07", "2030-03-11", "2030-03-14", "2030-03-18", "2030-03-21", "2030-03-25", "2030-03-28"]
    url = f"/{weekly['id']}/move"
    single = await plan.call("PUT", url, json={"at": "2030-03-11T22:00:00Z", "to_date": "2030-03-12", "scope": "one"})
    assert single["repeat"] == "none" and single["id"] != weekly["id"]
    assert dates(await plan.month())[:4] == ["2030-03-04", "2030-03-07", "2030-03-12", "2030-03-14"]
    await plan.call("PUT", url, json={"at": "2030-03-04T22:00:00Z", "to_date": "2030-03-05", "scope": "all"})
    found = dates(await plan.month())
    assert found == ["2030-03-05", "2030-03-07", "2030-03-12", "2030-03-12", "2030-03-14", "2030-03-19", "2030-03-21", "2030-03-26", "2030-03-28"]


async def test_undo_puts_the_date_back_in_the_repetition(plan):
    daily = await plan.create(repeat="daily")
    single = await plan.call("PUT", f"/{daily['id']}/move", json={"at": "2030-03-11T22:00:00Z", "to_date": "2030-03-12"})
    undo = {"day": "2030-03-11", "moved_id": single["id"]}
    await plan.call("PUT", f"/{daily['id']}/restore", json=undo, user="viewer", status=403)
    await plan.call("PUT", f"/{daily['id']}/restore", json=undo)
    assert dates(await plan.month()) == [f"2030-03-{day:02}" for day in range(4, 32)]
    await plan.call("PUT", f"/{daily['id']}/restore", json=undo, status=404)


async def test_moving_later_dates_keeps_the_earlier_ones(plan):
    weekly = await plan.create(repeat="weekly", weekdays=[0])
    await plan.call("PUT", f"/{weekly['id']}/move", json={"at": "2030-03-18T22:00:00Z", "to_date": "2030-03-20", "scope": "all"})
    assert dates(await plan.month()) == ["2030-03-04", "2030-03-11", "2030-03-20", "2030-03-27"]


async def test_pause_resume_and_remove_one_date(plan):
    daily = await plan.create(repeat="daily")
    await plan.call("POST", f"/{daily['id']}/pause")
    assert dates(await plan.month()) == [] and await plan.at(2030, 3, 4, 22, 0) == []
    resumed = await plan.call("POST", f"/{daily['id']}/resume")
    assert resumed["enabled"] and resumed["next_run_at"].startswith("2030-03-04T22:00")
    await plan.call("DELETE", f"/{daily['id']}", params={"at": "2030-03-06T22:00:00Z"})
    assert "2030-03-06" not in dates(await plan.month()) and "2030-03-07" in dates(await plan.month())
    once = await plan.create(start_date="2030-03-05")
    await plan.call("POST", f"/{once['id']}/pause")
    plan.clock.now = plan.clock.now.replace(day=20)
    await plan.call("POST", f"/{once['id']}/resume", status=409)


async def test_calendar_mixes_past_and_future_without_doubles(plan):
    async with plan.sessions() as db:
        old, known = plan.clock.now.replace(day=2), (await db.get(AgentTask, "audit-v1")).audit_plan
        db.add(AgentTask(id="old", project_id="shop", created_by="member", status="completed", engine_version="v2", started_at=old,
                         completed_at=old.replace(hour=11), audit_plan=known, findings_count=12, critical_count=2))
        db.add(AuditTask(id="simple", project_id="shop", created_by="owner", task_type="repository", status="failed", created_at=old))
        await db.commit()
    await plan.create(repeat="daily")
    events = await plan.month("viewer")
    [done] = [e for e in events if e["id"] == "task-old"]
    assert (done["state"], done["findings"], done["critical"], done["by"], done["link"]) == ("completed", 12, 2, "member", "/agent-audit/old")
    assert [e["kind"] for e in events if e["state"] == "failed"] == ["simple"]
    await plan.at(2030, 3, 4, 22, 0)
    events = await plan.month()
    # L'heure passée n'apparaît qu'une fois : sautée, et plus prévue.
    assert [e["state"] for e in events if e["at"].startswith("2030-03-04")] == ["skipped"]
    assert dates(events)[0] == "2030-03-05"


async def test_an_audit_started_by_the_planning_is_shown_once(plan, monkeypatch):
    await plan.create()
    started = await plan.at(2030, 3, 4, 22, 0, wait=False)
    await started[0]
    [run] = await plan.runs()
    async with plan.sessions() as db:
        (await db.get(AgentTask, run.task_id)).started_at = plan.clock.now
        await db.commit()
    assert [e["id"] for e in await plan.month() if e["at"].startswith("2030-03-04")] == [f"task-{run.task_id}"]


async def test_badge_and_waiting_run(plan):
    await plan.create()
    await plan.create(time="09:00")
    assert await plan.call("GET", "/badge") == {"today": 2, "problem_at": None}
    async with plan.sessions() as db:
        db.add(AgentTask(id="manual", project_id="shop", created_by="owner", status="running", engine_version="v2"))
        await db.commit()
    await plan.at(2030, 3, 4, 9, 1)
    assert (await plan.call("GET", "/badge"))["today"] == 2  # un en attente, un à venir
    [waiting] = await plan.runs()
    await plan.call("DELETE", f"/runs/{waiting.id}", user="viewer", status=403)
    await plan.call("DELETE", f"/runs/{waiting.id}")
    assert await plan.runs() == []
    await plan.at(2030, 3, 5, 9, 1)
    assert (await plan.call("GET", "/badge"))["problem_at"]
    await plan.call("GET", "/badge", params={"timezone": "Mars/Base"}, status=400)


async def test_deleting_the_planning_keeps_what_was_done(plan):
    daily = await plan.create(repeat="daily")
    await plan.at(2030, 3, 4, 22, 0)
    await plan.call("DELETE", f"/{daily['id']}")
    [run] = await plan.runs()
    assert run.schedule_id is None and run.reason == runner.UNCHANGED


async def test_member_removed_loses_edit(plan):
    mine = await plan.create(user="member")
    async with plan.sessions() as db:
        await db.delete(await db.scalar(select(ProjectMember).where(ProjectMember.user_id == "member")))
        await db.commit()
    await plan.call("DELETE", f"/{mine['id']}", user="member", status=403)
