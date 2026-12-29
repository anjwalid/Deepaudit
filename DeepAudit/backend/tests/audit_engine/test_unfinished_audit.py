"""Un audit arrêté avant la fin : la forme des réponses de l'IA, l'avancement et l'état affiché."""

import json

import pytest

from app.models.agent_task import AgentTask
from app.services.audit_engine.agents.assignments import _StaticVerifierSubmission
from app.services.audit_engine.runtime.tool_protocol import ToolExecutionResult, repair_arguments
from app.services.audit_engine.tools.blackboard import (
    BlackboardOpsTool,
    HunterBlackboardArgs,
    ReadBlackboardArgs,
)
from app.services.audit_engine.tools.submissions import (
    CriticSubmission,
    FindingInput,
    HunterSubmission,
    SliceComplete,
)

STEP = {"step": 1, "role": "source", "file_path": "a.py", "line_start": 1, "line_end": 1, "code_snippet": "x", "explanation": "e"}
FINDING = {"finding_id": "f1", "title": "t", "vulnerability_type": "sqli", "severity": "high", "evidence_chain": [STEP]}
REVIEW = {"finding_id": "f1", "verdict": "accepted", "confidence": 0.9, "reasoning": "ok"}
RECORD = {"finding_id": "f1", "verification_tier": "tier_c_static", "verification_status": "confirmed", "remediation_guide": "g", "fix_diff": "d"}


def _critic(**changes):
    return {"artifact_type": "critic_review", "payload": {**REVIEW, **changes}}


@pytest.mark.parametrize("model, args, path, expected", [
    (CriticSubmission, {"artifact_type": "critic_review", "payload": json.dumps(REVIEW)}, "payload.verdict", "accepted"),
    (CriticSubmission, {"artifact_type": "critic_review", **REVIEW}, "payload.finding_id", "f1"),
    (CriticSubmission, REVIEW, "payload.finding_id", "f1"),
    (CriticSubmission, _critic(severity="high"), "payload.verdict", "accepted"),
    (CriticSubmission, _critic(verdict="ACCEPTED"), "payload.verdict", "accepted"),
    (CriticSubmission, _critic(verdict="False positive"), "payload.verdict", "rejected_fp"),
    (CriticSubmission, _critic(confidence=90), "payload.confidence", 0.9),
    (CriticSubmission, _critic(counter_evidence=["pas de filtre"]), "payload.counter_evidence", [{"note": "pas de filtre"}]),
    (_StaticVerifierSubmission, {"artifact_type": "verification_record", "payload": {**RECORD, "verification_status": "Confirmed", "poc_script": None}},
     "payload.verification_status", "confirmed"),
    (FindingInput, {**FINDING, "evidence_chain": json.dumps([{**STEP, "step": None}, {k: v for k, v in STEP.items() if k != "step"}])}, "evidence_chain.1.step", 2),
    (SliceComplete, {"slice_id": "s", "summary": "x", "triaged_signals": None}, "triaged_signals", []),
])
def test_the_right_content_in_another_shape_is_kept(model, args, path, expected):
    value = repair_arguments(json.dumps(args), model).model_dump()
    for part in path.split("."):
        value = value[int(part) if part.isdigit() else part]
    assert value == expected


@pytest.mark.parametrize("model, args", [
    (CriticSubmission, _critic(verdict="peut-être")), (CriticSubmission, _critic(confidence=900)), (CriticSubmission, _critic(reasoning="")),
    (CriticSubmission, {}), (CriticSubmission, []), (CriticSubmission, "pas du json"), (HunterSubmission, {"payload": {}}),
    (FindingInput, {**FINDING, "evidence_chain": []}), (FindingInput, {**FINDING, "evidence_chain": [{**STEP, "code_snippet": None}]}),
])
def test_missing_content_is_never_invented(model, args):
    assert repair_arguments(json.dumps(args), model) is None


class _Board(BlackboardOpsTool):
    def __init__(self, model):
        self.args_model = model

    async def execute(self, args):
        return ToolExecutionResult(content=args.action)


@pytest.mark.parametrize("model, args, action", [
    (HunterBlackboardArgs, {"action": "read_digest", "symbol_key": None, "defense_primitive": None, "function_summary": None, "signal_id": ""}, "read_digest"),
    (ReadBlackboardArgs, {"action": "get_function_summary", "symbol_key": "a.b", "max_chars": 4000}, "get_function_summary"),
    (ReadBlackboardArgs, {}, "read_digest"),
])
async def test_unused_fields_do_not_block_the_shared_board(model, args, action):
    result = await _Board(model).run(json.dumps(args))
    assert not result.is_error and result.content == action


async def test_two_writes_in_one_call_are_still_refused():
    result = await _Board(HunterBlackboardArgs).run(
        {"action": "update_signal_triage", "signal_id": "s", "triage_status": "confirmed",
         "function_summary": {"symbol_key": "a", "file_path": "a.py", "signature": "", "taint_propagation": ""}})
    assert result.is_error and "function_summary" in result.content


@pytest.mark.parametrize("fields, expected", [
    ({"status": "completed"}, 100.0),
    ({"status": "completed", "error_message": "Audit incomplet", "slices_completed": 6, "slices_total": 8}, 71.2),
    ({"status": "completed", "error_message": "Audit incomplet", "slices_completed": 8, "slices_total": 8}, 95.0),
    ({"status": "running", "current_phase": "critic", "repo_stats": {"review_fraction": 0.0}}, 70.0),
    ({"status": "running", "current_phase": "critic", "repo_stats": {"review_fraction": 0.5}}, 75.0),
    ({"status": "running", "current_phase": "critic", "repo_stats": None}, 75.0),
    ({"status": "running", "current_phase": "verification", "repo_stats": {"review_fraction": 1}}, 95.0),
])
def test_progress_follows_the_real_work(fields, expected):
    assert AgentTask(engine_version="v2", **fields).progress_percentage == pytest.approx(expected, abs=0.1)
