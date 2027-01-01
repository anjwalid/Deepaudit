"""Ce que la file sait faire avec chaque genre de travail.

Chaque genre a quatre fonctions :
- `run` fait le travail et ne rend la main qu'à la fin ;
- `abandon` le marque en échec, avec une raison, quand il n'a pas pu partir ;
- `stopped` dit s'il s'est arrêté en laissant quelque chose à reprendre ;
- `resume` prépare cette reprise. Faux si son état a changé entre-temps.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_task import AgentTask, AgentTaskStatus
from app.models.audit import AuditTask
from app.models.fix_review import FixReview, FixReviewStatus
from app.models.work_queue import QueueTicket
from app.services import load, shared_model

AUDIT, REVIEW, ZIP_SCAN, REPOSITORY_SCAN, PLANNED = "audit", "review", "zip_scan", "repository_scan", "planned"


@dataclass(frozen=True)
class Kind:
    run: Callable[[QueueTicket, Callable], Awaitable[None]]
    abandon: Callable[[AsyncSession, str, str], Awaitable[None]]
    stopped: Callable[[AsyncSession, str], Awaitable[bool]]
    resume: Callable[[AsyncSession, str], Awaitable[bool]]


# Les imports tardifs évitent une boucle : ces modules utilisent eux-mêmes la file.

async def _run_audit(ticket: QueueTicket, session_factory: Callable) -> None:
    from app.api.v1.endpoints import agent_tasks

    await agent_tasks._execute_agent_task(ticket.work_id, **ticket.options)


async def _abandon_audit(db: AsyncSession, work_id: str, reason: str) -> None:
    await db.execute(
        update(AgentTask).where(AgentTask.id == work_id, AgentTask.status.in_((AgentTaskStatus.PENDING, AgentTaskStatus.RUNNING)))
        .values(status=AgentTaskStatus.FAILED, error_message=reason, completed_at=datetime.now(UTC))
    )


async def _audit_stopped(db: AsyncSession, work_id: str) -> bool:
    task = await db.get(AgentTask, work_id, populate_existing=True)
    # Un audit « terminé » avec un message a laissé des morceaux de côté.
    return task is not None and (
        task.status == AgentTaskStatus.FAILED or (task.status == AgentTaskStatus.COMPLETED and bool(task.error_message))
    )


async def resume_audit(db: AsyncSession, work_id: str) -> bool:
    from app.api.v1.endpoints import agent_tasks

    return await _audit_stopped(db, work_id) and await agent_tasks.mark_resumed(db, await db.get(AgentTask, work_id))


async def _run_review(ticket: QueueTicket, session_factory: Callable) -> None:
    from app.services.fix_tracking.worker import run_review

    await run_review(ticket.work_id, session_factory, **ticket.options)


async def _abandon_review(db: AsyncSession, work_id: str, reason: str) -> None:
    await db.execute(
        update(FixReview).where(FixReview.id == work_id, FixReview.status == FixReviewStatus.RUNNING)
        .values(status=FixReviewStatus.FAILED, error_message=reason, completed_at=datetime.now(UTC))
    )


async def _review_stopped(db: AsyncSession, work_id: str) -> bool:
    review = await db.get(FixReview, work_id, populate_existing=True)
    return review is not None and review.status == FixReviewStatus.FAILED and review.started_at is not None


async def resume_review(db: AsyncSession, work_id: str) -> bool:
    from app.api.v1.endpoints import fix_reviews

    return await fix_reviews.mark_running(db, work_id, (FixReviewStatus.FAILED,), FixReview.started_at.is_not(None))


async def _scan_settings(ticket: QueueTicket, session_factory: Callable) -> dict:
    """Le modèle et les limites au moment où l'analyse part, pas à celui du clic."""
    async with session_factory() as db:
        bundle = await shared_model.user_bundle(db, ticket.user_id)
        limits = await load.read(db)
    bundle["otherConfig"].update(llmConcurrency=limits.scan_requests, llmGapMs=limits.scan_gap_ms)
    return {**bundle, **({"scan_config": ticket.options["scan_config"]} if ticket.options.get("scan_config") else {})}


async def _run_zip_scan(ticket: QueueTicket, session_factory: Callable) -> None:
    from app.api.v1.endpoints import scan

    await scan.process_zip_task(ticket.work_id, session_factory, await _scan_settings(ticket, session_factory))


async def _run_repository_scan(ticket: QueueTicket, session_factory: Callable) -> None:
    from app.api.v1.endpoints import projects

    chosen = await _scan_settings(ticket, session_factory)
    await projects.scan_then_detect_languages(ticket.project_id, ticket.user_id, ticket.work_id, session_factory, chosen)


async def _abandon_scan(db: AsyncSession, work_id: str, reason: str) -> None:
    from app.services.scanner import record_scan_failure

    task = await db.get(AuditTask, work_id)
    if task and task.status == "pending":
        record_scan_failure(task, reason)
        task.status, task.completed_at = "failed", datetime.now(UTC)


async def _never(db: AsyncSession, work_id: str) -> bool:
    return False  # une analyse fichier par fichier ne sait pas reprendre au milieu


async def _run_planned(ticket: QueueTicket, session_factory: Callable) -> None:
    from app.services.planning import runner

    await runner.execute(ticket.work_id, session_factory)


async def _abandon_planned(db: AsyncSession, work_id: str, reason: str) -> None:
    from app.services.planning import runner

    await runner.abandon(db, work_id, reason)


async def _planned_stopped(db: AsyncSession, work_id: str) -> bool:
    from app.services.planning import runner

    return await runner.cut_short(db, work_id)


async def _resume_planned(db: AsyncSession, work_id: str) -> bool:
    from app.services.planning import runner

    return await runner.back_to_waiting(db, work_id)


KINDS: dict[str, Kind] = {
    AUDIT: Kind(_run_audit, _abandon_audit, _audit_stopped, resume_audit),
    REVIEW: Kind(_run_review, _abandon_review, _review_stopped, resume_review),
    ZIP_SCAN: Kind(_run_zip_scan, _abandon_scan, _never, _never),
    REPOSITORY_SCAN: Kind(_run_repository_scan, _abandon_scan, _never, _never),
    PLANNED: Kind(_run_planned, _abandon_planned, _planned_stopped, _resume_planned),
}
