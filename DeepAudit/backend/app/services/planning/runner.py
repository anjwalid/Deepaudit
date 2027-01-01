"""La boucle du planning : préparer les lancements dont l'heure est passée, puis les lancer un par un."""

import asyncio
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.permissions import ProjectPermission, user_has_project_permission_by_id
from app.db.session import async_session_factory
from app.models.agent_task import AgentTask, AgentTaskStatus
from app.models.audit import AuditTask
from app.models.fix_review import FixReview, FixReviewStatus
from app.models.project import Project
from app.models.schedule import AuditSchedule, RunStatus, ScheduledRun
from app.models.user import User
from app.services.audit_engine import persistence

from .dates import last_due, next_run

logger = logging.getLogger(__name__)

EVERY_SECONDS = 30
MINUTE = 60
MAX_DELAY = timedelta(hours=6)
_LOCK = 0x504C414E4E494E47 >> 1
_running: dict[str, asyncio.Task] = {}

UNCHANGED = "Rien n'a changé depuis le dernier audit"
TOO_LONG = "Durée maximale atteinte. Les résultats obtenus sont gardés."
MISSED = "Le serveur était éteint à l'heure prévue"


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def _owner_alive(db: AsyncSession, run: ScheduledRun) -> bool:
    if run.id in _running:
        return True
    owner = (run.owner or {}).get("worker_instance")
    if not isinstance(owner, int) or owner == persistence.worker_instance_id():
        return False
    if db.get_bind().dialect.name == "postgresql":
        return not await db.scalar(select(func.pg_try_advisory_xact_lock(owner)))
    return (run.owner or {}).get("worker_pid") != os.getpid()


async def collect_due(db: AsyncSession, now: datetime) -> None:
    """Transformer chaque heure passée en lancement à faire, une seule fois."""
    due = await db.scalars(
        select(AuditSchedule)
        .where(AuditSchedule.enabled.is_(True), AuditSchedule.next_run_at <= now)
        .with_for_update(skip_locked=True)
    )
    for schedule in due.all():
        first = aware(schedule.next_run_at)
        planned = last_due(schedule, first, now)
        late = now - planned > MAX_DELAY
        run = ScheduledRun(
            schedule_id=schedule.id, project_id=schedule.project_id, created_by=schedule.created_by, kind=schedule.kind,
            options=schedule.options or {}, repeated=schedule.repeat != "none", planned_at=planned,
            status=RunStatus.MISSED if late else RunStatus.WAITING, reason=MISSED if late else None,
            finished_at=now if late else None,
        )
        try:
            async with db.begin_nested():
                db.add(run)
        except IntegrityError:
            logger.info("Lancement déjà enregistré pour %s à %s", schedule.id, planned)
        schedule.next_run_at = next_run(schedule, now)


async def close_lost(db: AsyncSession, now: datetime) -> None:
    """Un lancement dont le serveur a disparu ne doit pas bloquer les suivants."""
    for run in (await db.scalars(select(ScheduledRun).where(ScheduledRun.status == RunStatus.RUNNING))).all():
        if not await _owner_alive(db, run):
            run.status, run.finished_at = RunStatus.FAILED, now
            run.reason = "Interrompu par le redémarrage du serveur"


def _busy(project_id) -> tuple:
    """Un audit ou un suivi de ce projet tourne déjà, lancé à la main ou par le planning."""
    return (
        exists().where(AgentTask.project_id == project_id, AgentTask.status.in_((AgentTaskStatus.PENDING, AgentTaskStatus.RUNNING))),
        exists().where(AuditTask.project_id == project_id, AuditTask.status.in_(("pending", "running"))),
        exists().where(FixReview.project_id == project_id, FixReview.status.in_((FixReviewStatus.PREPARING, FixReviewStatus.RUNNING))),
    )


async def claim_next(db: AsyncSession, now: datetime) -> str | None:
    """Réserver le plus ancien lancement possible, sans dépasser le nombre permis."""
    if db.get_bind().dialect.name == "postgresql" and not await db.scalar(select(func.pg_try_advisory_xact_lock(_LOCK))):
        return None
    active = await db.scalar(select(func.count(ScheduledRun.id)).where(ScheduledRun.status == RunStatus.RUNNING))
    if active >= settings.PLANNING_MAX_PARALLEL:
        return None
    run = await db.scalar(
        select(ScheduledRun)
        .where(ScheduledRun.status == RunStatus.WAITING, ~or_(*_busy(ScheduledRun.project_id)))
        .order_by(ScheduledRun.planned_at, ScheduledRun.id).limit(1).with_for_update(skip_locked=True)
    )
    if run is None:
        return None
    # Un autre serveur a pu le prendre entre la lecture et ici.
    taken = await db.execute(
        update(ScheduledRun).where(ScheduledRun.id == run.id, ScheduledRun.status == RunStatus.WAITING)
        .values(status=RunStatus.RUNNING, started_at=now, owner=persistence.worker_identity(), reason=None)
    )
    return run.id if taken.rowcount else None


async def tick(session_factory: Callable = async_session_factory, now: datetime | None = None) -> list[asyncio.Task]:
    """Un tour de boucle. Rend les lancements démarrés."""
    now = now or datetime.now(UTC)
    async with session_factory() as db:
        await collect_due(db, now)
        await close_lost(db, now)
        await db.commit()
    started = []
    while True:
        async with session_factory() as db:
            run_id = await claim_next(db, now)
            await db.commit()
        if run_id is None:
            return started
        work = asyncio.create_task(execute(run_id, session_factory))
        _running[run_id] = work
        work.add_done_callback(lambda _, key=run_id: _running.pop(key, None))
        started.append(work)


async def planning_loop() -> None:
    while True:
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            # Une panne passagère de la base ne doit pas arrêter le planning.
            logger.exception("Tour de planning en échec")
        await asyncio.sleep(EVERY_SECONDS)


class _Refused(Exception):
    """Ce planning ne peut plus rien lancer tant que quelqu'un ne le corrige pas."""


async def _finish(session_factory, run_id: str, status: str, reason: str | None = None, **values) -> None:
    async with session_factory() as db:
        await db.execute(
            update(ScheduledRun).where(ScheduledRun.id == run_id, ScheduledRun.status == RunStatus.RUNNING)
            .values(status=status, reason=reason, finished_at=datetime.now(UTC), **values)
        )
        await db.commit()


async def execute(run_id: str, session_factory: Callable) -> None:
    try:
        async with session_factory() as db:
            run = await db.get(ScheduledRun, run_id)
            project, user = await db.get(Project, run.project_id), await db.get(User, run.created_by)
            if project is None or not project.is_active:
                raise _Refused("Le projet n'est plus actif")
            allowed, _ = await user_has_project_permission_by_id(db, project, run.created_by, ProjectPermission.SCAN)
            if not allowed:
                raise _Refused("La personne qui a planifié n'a plus accès au projet")
        minutes = (run.options or {}).get("max_minutes")
        work = asyncio.create_task(_launch(run, project, user, session_factory))
        try:
            await asyncio.wait({work}, timeout=minutes * MINUTE if minutes else None)
            if not work.done():
                await _stop_work(session_factory, run_id)
                await _finish(session_factory, run_id, RunStatus.FAILED, TOO_LONG)
                return
            await _finish(session_factory, run_id, *work.result())
        finally:
            if not work.done():
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)
    except _Refused as exc:
        async with session_factory() as db:
            await db.execute(
                update(AuditSchedule).where(AuditSchedule.id == run.schedule_id).values(enabled=False, stop_reason=str(exc), next_run_at=None)
            )
            await db.commit()
        await _finish(session_factory, run_id, RunStatus.FAILED, str(exc))
    except HTTPException as exc:
        await _finish(session_factory, run_id, RunStatus.FAILED, str(exc.detail))
    except Exception as exc:
        logger.exception("Lancement prévu %s en échec", run_id)
        await _finish(session_factory, run_id, RunStatus.FAILED, str(exc).strip()[:500] or type(exc).__name__)


async def _stop_work(session_factory, run_id: str) -> None:
    """Arrêter l'audit en gardant ses résultats, comme le bouton « Arrêter »."""
    async with session_factory() as db:
        run = await db.get(ScheduledRun, run_id)
        now = datetime.now(UTC)
        if run.task_id:
            persistence.request_task_cancel(run.task_id)
            await db.execute(
                update(AgentTask).where(AgentTask.id == run.task_id, AgentTask.status.in_((AgentTaskStatus.PENDING, AgentTaskStatus.RUNNING)))
                .values(status=AgentTaskStatus.CANCELLED, completed_at=now)
            )
        if run.review_id:
            review = await db.get(FixReview, run.review_id)
            if review.audit_task_id:
                persistence.request_task_cancel(review.audit_task_id)
            await db.execute(
                update(FixReview).where(FixReview.id == run.review_id, FixReview.status.in_(FixReviewStatus.ACTIVE))
                .values(status=FixReviewStatus.CANCELLED, run_id=None, completed_at=now)
            )
        await db.commit()


async def _attach(session_factory, run_id: str, **values) -> None:
    async with session_factory() as db:
        await db.execute(update(ScheduledRun).where(ScheduledRun.id == run_id).values(**values))
        await db.commit()


async def _latest(db: AsyncSession, project_id: str) -> tuple[FixReview | None, AgentTask | None]:
    """La dernière version connue du projet : un suivi terminé ou un audit complet terminé."""
    review = await db.scalar(
        select(FixReview).where(FixReview.project_id == project_id, FixReview.status == FixReviewStatus.COMPLETED)
        .order_by(func.coalesce(FixReview.completed_at, FixReview.created_at).desc()).limit(1)
    )
    tasks = await db.scalars(
        select(AgentTask).where(AgentTask.project_id == project_id, AgentTask.status == AgentTaskStatus.COMPLETED)
        .order_by(func.coalesce(AgentTask.completed_at, AgentTask.created_at).desc()).limit(50)
    )
    # L'audit des nouveautés fait partie d'un suivi : ce n'est pas une version à lui seul.
    task = next((task for task in tasks if not (task.audit_scope or {}).get("fix_review_id")), None)
    if review and task and task.completed_at and aware(task.completed_at) > aware(review.completed_at):
        review = None
    return review, task


async def _current_fingerprint(session_factory, run: ScheduledRun) -> str:
    """Identifier le code actuel du projet, sans IA."""
    from app.services.audit_engine.workspace_loader import cleanup_workspace, load_project_workspace
    from app.services.fix_tracking.worker import _loader_options

    project, _, options = await _loader_options(session_factory, run.project_id, run.created_by)
    workspace = f"plan-{uuid4()}"
    try:
        _, fingerprint = await load_project_workspace(
            project, workspace, workspace_id=workspace, branch_name=(run.options or {}).get("branch_name"),
            with_fingerprint=True, **options,
        )
        return fingerprint
    finally:
        await asyncio.to_thread(cleanup_workspace, workspace)


async def _launch(run: ScheduledRun, project: Project, user: User, session_factory: Callable) -> tuple[str, str | None]:
    options = run.options or {}
    async with session_factory() as db:
        review, task = await _latest(db, run.project_id)
    if run.kind == "follow_up" and (review or task):
        return await _follow_up(run, user, review, task, session_factory)
    if run.repeated and (review or task):
        # Un suivi limité aux corrections n'a pas relu le reste du code.
        full = review and review.mode != "fixes"
        known = review.source_fingerprint if full else (task.audit_plan or {}).get("source_fingerprint") if task else None
        if known and await _current_fingerprint(session_factory, run) == known:
            return RunStatus.SKIPPED, UNCHANGED
    return await _audit(run, project, user, options, session_factory)


async def _audit(run, project, user, options: dict, session_factory) -> tuple[str, str | None]:
    from app.api.v1.endpoints import agent_tasks

    request = agent_tasks.AgentTaskCreate(
        project_id=project.id, name=options.get("name") or f"{project.name}, audit planifié",
        engine_mode=options.get("engine_mode") or "standard", verification_level=options.get("verification_level") or "sandbox",
        token_budget=options.get("token_budget"), branch_name=options.get("branch_name"),
    )
    async with session_factory() as db:
        created = await agent_tasks.add_agent_task(db, project, request, user)
        task_id = created.id
    await _attach(session_factory, run.id, task_id=task_id)
    await agent_tasks._execute_agent_task(task_id)
    async with session_factory() as db:
        task = await db.get(AgentTask, task_id)
    if task is None:
        return RunStatus.FAILED, "L'audit a été supprimé pendant son exécution"
    if task.status == AgentTaskStatus.COMPLETED:
        return RunStatus.DONE, None
    return RunStatus.FAILED, task.error_message or "Audit arrêté"


async def _follow_up(run, user, review, task, session_factory) -> tuple[str, str | None]:
    from app.api.v1.endpoints import fix_reviews
    from app.services.fix_tracking.worker import prepare_review, run_review

    options = run.options or {}
    base = {"base_review_id": review.id} if review else {"base_task_id": task.id}
    async with session_factory() as db:
        review_id = await fix_reviews.add_review(
            db, fix_reviews.ReviewCreate(project_id=run.project_id, branch_name=options.get("branch_name"), **base), user
        )
    await _attach(session_factory, run.id, review_id=review_id)
    await prepare_review(review_id, session_factory)
    async with session_factory() as db:
        created, _ = await fix_reviews._review(db, review_id, user)
        if created.status != FixReviewStatus.READY:
            return RunStatus.FAILED, created.error_message or "La comparaison des versions n'a pas pu se faire"
        changes = created.changes or {}
        if changes.get("same_code"):
            await fix_reviews.remove_review(db, created)
            await db.commit()
            return RunStatus.SKIPPED, UNCHANGED
        scope = {"sandbox": "high", "analysis_only": "none", "no_sandbox": "off"}[options.get("verification_level") or "sandbox"]
        # Sans la version de départ, seules les corrections peuvent être vérifiées.
        mode = "fixes" if not changes.get("known") else "both" if created.items else "new"
        await fix_reviews.begin_review(
            db, created, user, fix_reviews.ReviewStart(mode=mode, sandbox_scope=scope, token_budget=options.get("token_budget") or None)
        )
    await run_review(review_id, session_factory)
    async with session_factory() as db:
        done = await db.get(FixReview, review_id)
    if done is None:
        return RunStatus.FAILED, "Le suivi a été supprimé pendant son exécution"
    if done.status == FixReviewStatus.COMPLETED:
        return RunStatus.DONE, None
    return RunStatus.FAILED, done.error_message or "Suivi arrêté"

