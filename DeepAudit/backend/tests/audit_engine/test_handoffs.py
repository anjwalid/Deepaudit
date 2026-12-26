"""Le schéma ne montre que des passages réellement enregistrés."""

import json

from app.models import AgentCheckpoint, AgentEvent, AgentTask, AgentTreeNode, Project
from tests.test_administration import auth


async def seed(sessions):
    async with sessions() as db:
        db.add(Project(id="p", name="p", owner_id="owner", source_type="zip"))
        await db.flush()
        db.add(AgentTask(id="t", project_id="p", created_by="owner", name="t", engine_version="v2"))
        await db.flush()

        def event(sequence, kind, agent, finding=None, **artifact):
            db.add(
                AgentEvent(
                    task_id="t", sequence=sequence, event_type=kind, agent_id=agent,
                    finding_id=finding, event_metadata={"artifact": artifact},
                )
            )

        event(1, "artifact_submitted", "architect-1", artifact_type="architecture_plan",
              slices=[{"slice_id": "zone-a"}, "invalide", {"autre": 1}])
        event(2, "finding_new", "hunter-2", "f1", title="Un", severity="critical")
        event(3, "finding_new", "hunter-2", "f2", title="Deux", severity="low")
        event(4, "finding_new", "hunter-3", "f3", title="Trois", severity="high")
        event(5, "finding_update", "critic-4", "f1", verdict="downgraded", calibrated_severity="high")
        event(6, "finding_rejected_fp", "critic-4", "f2", verdict="rejected_fp")
        event(7, "finding_verified", "verifier-6", "f1", verification_status="confirmed",
              verification_tier="tier_c_static")
        event(8, "thinking", "critic-4")
        for agent, status, state in (
            ("critic-5", "running", json.dumps({"finding_ids": ["f3", "inconnu"]})),
            ("critic-7", "failed", json.dumps({"finding_ids": ["f3"]})),
            ("critic-8", "running", "illisible"),
        ):
            db.add(AgentTreeNode(task_id="t", agent_id=agent, agent_name=agent, agent_type="critic",
                                 role="critic", status=status, depth=1))
            db.add(AgentCheckpoint(task_id="t", agent_id=agent, agent_name=agent, agent_type="critic",
                                   status=status, state_data=state))
        await db.commit()


async def test_handoffs_follow_each_finding_and_the_live_assignments(rbac_client, rbac_sessions):
    await seed(rbac_sessions)
    response = await rbac_client.get("/agent-tasks/t/handoffs", headers=auth("owner"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["planned_slices"] == ["zone-a"]
    first, second, third = body["findings"]
    assert first == {
        "finding_id": "f1", "title": "Un", "severity": "high", "found_by": "hunter-2",
        "reviewed_by": "critic-4", "verdict": "downgraded", "verified_by": "verifier-6",
        "verification_status": "confirmed", "verification_tier": "tier_c_static",
    }
    assert (second["verdict"], second["verified_by"]) == ("rejected_fp", None)
    # En cours : l'agent est connu, le verdict ne l'est pas encore.
    assert (third["reviewed_by"], third["verdict"]) == ("critic-5", None)


async def test_handoffs_require_access_to_the_project(rbac_client, rbac_sessions):
    await seed(rbac_sessions)
    assert (await rbac_client.get("/agent-tasks/t/handoffs", headers=auth("outsider"))).status_code == 403
    assert (await rbac_client.get("/agent-tasks/x/handoffs", headers=auth("owner"))).status_code == 404
