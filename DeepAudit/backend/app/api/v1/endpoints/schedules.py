"""Planning des audits : calendrier, lancements prévus et audits répétés."""

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.core.permissions import (
    ProjectPermission,
    accessible_projects_filter,
    get_project_effective_role,
    has_project_permission,
    require_project_permission,
    require_task_mutation_permission,
)
from app.db.session import get_db
from app.models.agent_task import AgentTask
from app.models.audit import AuditTask
from app.models.fix_review import FixReview, FixReviewItem, FixVerdict
from app.models.project import Project
from app.models.schedule import AuditSchedule, RunStatus, ScheduledRun
from app.models.user import User
from app.services import quotas, work_queue
from app.services.audit_engine.workspace_loader import validate_branch_name
from app.services.planning.dates import local_day, moment, next_run, occurrences, zone
from app.services.planning.runner import add_to_queue, aware

router = APIRouter()

MAX_RANGE = timedelta(days=62)
MAX_PER_PROJECT = 50


class Options(BaseModel):
    verification_level: Literal["sandbox", "analysis_only", "no_sandbox"] = "sandbox"
    token_budget: int | None = Field(None, ge=0, le=200_000_000)
    max_minutes: int | None = Field(None, ge=5, le=1440)
    branch_name: str | None = Field(None, max_length=255)

    @field_validator("branch_name")
    @classmethod
    def branch(cls, value):
        value = (value or "").strip() or None
        if value and not validate_branch_name(value):
            raise ValueError("Nom de branche non valide")
        return value


class ScheduleBody(BaseModel):
    project_id: str
    name: str | None = Field(None, max_length=255)
    kind: Literal["audit", "follow_up"] = "audit"
    start_date: date
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str = Field("UTC", max_length=64)
    repeat: Literal["none", "daily", "weekly", "monthly"] = "none"
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    options: Options = Field(default_factory=Options)

    @field_validator("timezone")
    @classmethod
    def known_zone(cls, value):
        zone(value)
        return value

    @field_validator("weekdays")
    @classmethod
    def real_days(cls, value):
        if any(day not in range(7) for day in value):
            raise ValueError("Jour de la semaine non valide")
        return sorted(set(value))


class ScheduleUpdate(ScheduleBody):
    project_id: str | None = None


class Move(BaseModel):
    at: datetime
    to_date: date
    scope: Literal["one", "all"] = "one"


class Restore(BaseModel):
    day: date
    moved_id: str


def _now() -> datetime:
    return datetime.now(UTC)


async def _schedule(db: AsyncSession, schedule_id: str, user: User, *, edit: bool = True) -> AuditSchedule:
    schedule = await db.get(AuditSchedule, schedule_id, with_for_update=edit)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Planning introuvable")
    if edit:
        await require_task_mutation_permission(
            db, schedule.project_id, schedule.created_by, user, detail="Seuls la personne qui a planifié et l'admin du projet peuvent modifier ce planning"
        )
    else:
        await require_project_permission(db, schedule.project_id, user, ProjectPermission.VIEW)
    return schedule


def _fill(schedule: AuditSchedule, body: ScheduleBody, now: datetime) -> None:
    schedule.name = (body.name or "").strip() or None
    schedule.kind, schedule.options = body.kind, body.options.model_dump(exclude_none=True)
    schedule.start_date, schedule.time, schedule.timezone = body.start_date.isoformat(), body.time, body.timezone
    schedule.repeat = body.repeat
    schedule.weekdays = (body.weekdays or [body.start_date.weekday()]) if body.repeat == "weekly" else None
    if body.repeat == "none" and moment(body.start_date, body.time, body.timezone) < now - timedelta(minutes=1):
        raise HTTPException(status_code=400, detail="Choisissez une date et une heure à venir")
    _plan_next(schedule, now)


def _plan_next(schedule: AuditSchedule, now: datetime) -> None:
    # Une minute de marge : « maintenant » reste valable le temps d'envoyer le formulaire.
    schedule.next_run_at = next_run(schedule, now - timedelta(minutes=1)) if schedule.enabled else None


async def _serialize(db: AsyncSession, schedules: list[AuditSchedule], user: User) -> list[dict[str, Any]]:
    users = {u.id: u.full_name or u.email for u in await db.scalars(select(User).where(User.id.in_({s.created_by for s in schedules})))}
    rights = {}
    for project in await db.scalars(select(Project).where(Project.id.in_({s.project_id for s in schedules}))):
        rights[project.id] = (project.name, await get_project_effective_role(db, project, user))
    result = []
    for schedule in schedules:
        name, role = rights.get(schedule.project_id, ("", None))
        result.append({
            "id": schedule.id, "project_id": schedule.project_id, "project_name": name, "name": schedule.name, "kind": schedule.kind,
            "start_date": schedule.start_date, "time": schedule.time, "timezone": schedule.timezone, "repeat": schedule.repeat,
            "weekdays": schedule.weekdays or [], "options": schedule.options or {}, "enabled": schedule.enabled,
            "stop_reason": schedule.stop_reason, "next_run_at": aware(schedule.next_run_at) if schedule.next_run_at else None,
            "created_by": users.get(schedule.created_by, ""), "can_edit": _can_edit(role, schedule.created_by, user),
        })
    return result


def _can_edit(role: str | None, created_by: str, user: User) -> bool:
    return has_project_permission(role, ProjectPermission.MANAGE_TASKS) or (
        created_by == user.id and has_project_permission(role, ProjectPermission.SCAN)
    )


@router.get("/")
async def list_schedules(
    project_id: str = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> list[dict[str, Any]]:
    """Les plannings encore utiles d'un projet : à venir, répétés ou arrêtés."""
    await require_project_permission(db, project_id, current_user, ProjectPermission.VIEW)
    rows = await db.scalars(
        select(AuditSchedule).where(
            AuditSchedule.project_id == project_id,
            or_(AuditSchedule.next_run_at.is_not(None), AuditSchedule.enabled.is_(False)),
        ).order_by(AuditSchedule.next_run_at, AuditSchedule.created_at).limit(200)
    )
    return await _serialize(db, list(rows), current_user)


@router.post("/", status_code=201)
async def create_schedule(
    body: ScheduleBody, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, Any]:
    await require_project_permission(db, body.project_id, current_user, ProjectPermission.SCAN)
    total = await db.scalar(select(func.count(AuditSchedule.id)).where(AuditSchedule.project_id == body.project_id, AuditSchedule.next_run_at.is_not(None)))
    if total >= MAX_PER_PROJECT:
        raise HTTPException(status_code=409, detail=f"Ce projet a déjà {MAX_PER_PROJECT} plannings actifs. Supprimez-en un d'abord.")
    body.options.token_budget = quotas.cap_token_budget(current_user, body.options.token_budget)
    schedule = AuditSchedule(project_id=body.project_id, created_by=current_user.id, enabled=True)
    _fill(schedule, body, _now())
    db.add(schedule)
    await db.commit()
    return (await _serialize(db, [schedule], current_user))[0]


@router.patch("/{schedule_id}")
async def update_schedule(
    schedule_id: str, body: ScheduleUpdate, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, Any]:
    schedule = await _schedule(db, schedule_id, current_user)
    body.options.token_budget = quotas.cap_token_budget(current_user, body.options.token_budget)
    if (schedule.start_date, schedule.repeat) != (body.start_date.isoformat(), body.repeat):
        schedule.excluded = schedule.end_date = None
    _fill(schedule, body, _now())
    await db.commit()
    return (await _serialize(db, [schedule], current_user))[0]


@router.post("/{schedule_id}/{action}")
async def pause_or_resume(
    schedule_id: str, action: Literal["pause", "resume"], db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> dict[str, Any]:
    schedule = await _schedule(db, schedule_id, current_user)
    schedule.enabled, schedule.stop_reason = action == "resume", None
    _plan_next(schedule, _now())
    if schedule.enabled and schedule.next_run_at is None:
        raise HTTPException(status_code=409, detail="La date est passée : modifiez le planning pour choisir une nouvelle date")
    await db.commit()
    return (await _serialize(db, [schedule], current_user))[0]


def _copy(schedule: AuditSchedule, **values) -> AuditSchedule:
    same = {key: getattr(schedule, key) for key in ("project_id", "created_by", "name", "kind", "options", "time", "timezone")}
    return AuditSchedule(enabled=True, **{**same, **values})


def _require_occurrence(schedule: AuditSchedule, at: datetime, now: datetime) -> date:
    at = aware(at)
    if at <= now:
        raise HTTPException(status_code=409, detail="Cet audit est déjà parti ou son heure est passée")
    if not schedule.enabled or next(occurrences(schedule, at - timedelta(seconds=1), at, limit=1), None) is None:
        raise HTTPException(status_code=409, detail="Ce planning a changé. Rechargez le calendrier.")
    return local_day(at, schedule.timezone)


@router.put("/{schedule_id}/move")
async def move(
    schedule_id: str, body: Move, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, Any]:
    """Déplacer un audit prévu sur un autre jour, à la même heure."""
    schedule, now = await _schedule(db, schedule_id, current_user), _now()
    day = _require_occurrence(schedule, body.at, now)
    if moment(body.to_date, schedule.time, schedule.timezone) <= now:
        raise HTTPException(status_code=400, detail="Impossible de déplacer un audit dans le passé")
    target, moved = body.to_date.isoformat(), schedule
    if schedule.repeat != "none" and body.scope == "one":
        # Cette date sort de la répétition et devient un audit prévu une seule fois.
        schedule.excluded = sorted({*(schedule.excluded or ()), day.isoformat()})
        moved = _copy(schedule, start_date=target, repeat="none")
        db.add(moved)
    else:
        if schedule.repeat != "none" and aware(body.at) > aware(schedule.next_run_at):
            # Les dates d'avant ne bougent pas : la suite devient un autre planning.
            moved = _copy(schedule, start_date=day.isoformat(), repeat=schedule.repeat, weekdays=schedule.weekdays,
                          excluded=schedule.excluded, end_date=schedule.end_date)
            schedule.end_date = (day - timedelta(days=1)).isoformat()
            db.add(moved)
        if schedule.repeat == "weekly":
            moved.weekdays = sorted({*(moved.weekdays or [day.weekday()])} - {day.weekday()} | {body.to_date.weekday()})
            # Les autres jours de la semaine gardent leur départ.
            moved.start_date = min(body.to_date, day).isoformat()
        else:
            moved.start_date = target
        moved.excluded = [other for other in moved.excluded or () if other != target] or None
    _plan_next(moved, now)
    _plan_next(schedule, now)
    await db.commit()
    return (await _serialize(db, [moved], current_user))[0]


@router.put("/{schedule_id}/restore")
async def restore(
    schedule_id: str, body: Restore, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, str]:
    """« Annuler » le déplacement d'une seule date : elle revient dans la répétition."""
    schedule, moved = await _schedule(db, schedule_id, current_user), await _schedule(db, body.moved_id, current_user)
    day = body.day.isoformat()
    if moved.repeat != "none" or moved.project_id != schedule.project_id or day not in (schedule.excluded or ()):
        raise HTTPException(status_code=409, detail="Ce déplacement ne peut plus être annulé")
    schedule.excluded = [other for other in schedule.excluded if other != day] or None
    await db.delete(moved)
    _plan_next(schedule, _now())
    await db.commit()
    return {"message": "Déplacement annulé"}


@router.delete("/{schedule_id}")
async def delete_schedule(
    schedule_id: str, at: datetime | None = Query(None), db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> dict[str, str]:
    """Supprimer le planning, ou seulement une de ses dates avec `at`. Les audits déjà faits restent."""
    schedule = await _schedule(db, schedule_id, current_user)
    if at is not None and schedule.repeat != "none":
        day = _require_occurrence(schedule, at, _now())
        schedule.excluded = sorted({*(schedule.excluded or ()), day.isoformat()})
        _plan_next(schedule, _now())
    else:
        waiting = select(ScheduledRun.id).where(ScheduledRun.schedule_id == schedule.id, ScheduledRun.status == RunStatus.WAITING)
        await work_queue.withdraw(db, *await db.scalars(waiting))
        await db.execute(delete(ScheduledRun).where(ScheduledRun.schedule_id == schedule.id, ScheduledRun.status == RunStatus.WAITING))
        await db.delete(schedule)
    await db.commit()
    return {"message": "Planning supprimé"}


async def _run(db: AsyncSession, run_id: str, user: User) -> ScheduledRun:
    run = await db.get(ScheduledRun, run_id, with_for_update=True)
    if run is None:
        raise HTTPException(status_code=404, detail="Lancement introuvable")
    await require_task_mutation_permission(db, run.project_id, run.created_by, user)
    return run


@router.put("/runs/{run_id}/launch")
async def launch_now(
    run_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, str]:
    """« Lancer maintenant » un audit manqué, sauté ou en échec. Il passe par la même file."""
    run = await _run(db, run_id, current_user)
    if run.status in (RunStatus.WAITING, RunStatus.RUNNING, RunStatus.DONE):
        raise HTTPException(status_code=409, detail="Ce lancement est déjà en attente, en cours ou terminé")
    # Demandé à la main : on le fait même si rien n'a changé.
    run.status, run.reason, run.repeated = RunStatus.WAITING, None, False
    run.task_id = run.review_id = run.started_at = run.finished_at = None
    await add_to_queue(db, run, _now())
    await db.commit()
    return {"message": "L'audit partira dans moins d'une minute, dès que son tour arrive"}


@router.delete("/runs/{run_id}")
async def remove_run(
    run_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, str]:
    """Retirer de la file, ou effacer du calendrier un lancement qui n'a pas eu lieu."""
    run = await _run(db, run_id, current_user)
    if run.status == RunStatus.RUNNING or run.task_id or run.review_id:
        raise HTTPException(status_code=409, detail="Cet audit a démarré : arrêtez-le depuis sa page")
    await work_queue.withdraw(db, run.id)
    await db.delete(run)
    await db.commit()
    return {"message": "Lancement retiré"}


def _event(project: Project, **values) -> dict[str, Any]:
    return {
        "end": None, "schedule_id": None, "run_id": None, "link": None, "reason": None, "findings": None, "critical": None,
        "repeat": "none", "verification_level": None, "can_edit": False, "counts": None,
        "project_id": project.id, "project_name": project.name, **values,
    }


@router.get("/calendar")
async def calendar(
    start: datetime, end: datetime, project_id: str | None = None,
    db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user),
) -> list[dict[str, Any]]:
    """Tout ce qui s'est passé et tout ce qui est prévu entre deux dates, pour les projets accessibles."""
    start, end, now = aware(start), aware(end), _now()
    if not timedelta(0) < end - start <= MAX_RANGE:
        raise HTTPException(status_code=400, detail="Période non valide")
    query = select(Project).where(Project.is_active.is_(True), accessible_projects_filter(current_user))
    if project_id:
        query = query.where(Project.id == project_id)
    projects = {project.id: project for project in await db.scalars(query)}
    if not projects:
        return []
    roles = {key: await get_project_effective_role(db, project, current_user) for key, project in projects.items()}
    people: dict[str, str] = {}
    events = []

    def span(model):
        began = func.coalesce(model.started_at, model.created_at)
        return (model.project_id.in_(projects), began >= start, began < end)

    tasks = list(await db.scalars(select(AgentTask).where(*span(AgentTask)).order_by(AgentTask.created_at).limit(1000)))
    reviews = list(await db.scalars(select(FixReview).where(*span(FixReview), FixReview.started_at.is_not(None)).limit(1000)))
    simple = list(await db.scalars(select(AuditTask).where(*span(AuditTask)).limit(1000)))
    runs = list(await db.scalars(
        select(ScheduledRun).where(ScheduledRun.project_id.in_(projects), ScheduledRun.planned_at >= start, ScheduledRun.planned_at < end).limit(1000)
    ))
    schedules = list(await db.scalars(
        select(AuditSchedule).where(AuditSchedule.project_id.in_(projects), AuditSchedule.enabled.is_(True), AuditSchedule.next_run_at.is_not(None))
    ))
    ids = {row.created_by for row in (*tasks, *reviews, *simple, *runs, *schedules)}
    for user in await db.scalars(select(User).where(User.id.in_(ids))):
        people[user.id] = user.full_name or user.email

    for task in tasks:
        if (task.audit_scope or {}).get("fix_review_id"):
            continue  # déjà compté dans son suivi
        state = task.status if task.status in ("completed", "failed", "cancelled", "running") else "running"
        events.append(_event(
            projects[task.project_id], id=f"task-{task.id}", kind="audit", state=state, at=aware(task.started_at or task.created_at),
            end=aware(task.completed_at) if task.completed_at else None, by=people.get(task.created_by, ""), link=f"/agent-audit/{task.id}",
            findings=task.findings_count or 0, critical=task.critical_count or 0, reason=task.error_message, verification_level=task.verification_level,
        ))
    counts = await _review_counts(db, [review.id for review in reviews])
    for review in reviews:
        state = review.status if review.status in ("completed", "failed", "cancelled") else "running"
        events.append(_event(
            projects[review.project_id], id=f"review-{review.id}", kind="follow_up", state=state, at=aware(review.started_at),
            end=aware(review.completed_at) if review.completed_at else None, by=people.get(review.created_by, ""),
            link=f"/projects/{review.project_id}?tab=follow-up", reason=review.error_message, counts=counts.get(review.id),
        ))
    for task in simple:
        state = task.status if task.status in ("completed", "failed", "cancelled") else "running"
        events.append(_event(
            projects[task.project_id], id=f"simple-{task.id}", kind="simple", state=state, at=aware(task.started_at or task.created_at),
            end=aware(task.completed_at) if task.completed_at else None, by=people.get(task.created_by, ""), link=f"/tasks/{task.id}",
            findings=task.issues_count or 0,
        ))
    for run in runs:
        if run.task_id or run.review_id or run.status == RunStatus.DONE:
            continue  # l'audit lui-même est déjà dans la liste
        events.append(_event(
            projects[run.project_id], id=f"run-{run.id}", run_id=run.id, kind=run.kind, state=run.status if run.status != RunStatus.DONE else "completed",
            at=aware(run.planned_at), by=people.get(run.created_by, ""), reason=run.reason,
            verification_level=(run.options or {}).get("verification_level"), can_edit=_can_edit(roles[run.project_id], run.created_by, current_user),
        ))
    for schedule in schedules:
        after = max(start - timedelta(microseconds=1), now - timedelta(minutes=1))
        for at in occurrences(schedule, after, end - timedelta(microseconds=1), limit=100):
            if at < aware(schedule.next_run_at):
                continue
            events.append(_event(
                projects[schedule.project_id], id=f"plan-{schedule.id}-{at.isoformat()}", schedule_id=schedule.id, kind=schedule.kind, state="planned",
                at=at, by=people.get(schedule.created_by, ""), repeat=schedule.repeat, verification_level=(schedule.options or {}).get("verification_level"),
                can_edit=_can_edit(roles[schedule.project_id], schedule.created_by, current_user),
            ))
    return sorted(events, key=lambda event: (event["at"], event["project_name"]))


async def _review_counts(db: AsyncSession, ids: list[str]) -> dict[str, dict[str, int]]:
    result: dict[str, dict[str, int]] = {key: dict.fromkeys((*FixVerdict.ALL, "new"), 0) for key in ids}
    if not ids:
        return result
    verdict = func.coalesce(FixReviewItem.manual_verdict, FixReviewItem.verdict)
    for review_id, value, total in await db.execute(
        select(FixReviewItem.review_id, verdict, func.count()).where(FixReviewItem.review_id.in_(ids)).group_by(FixReviewItem.review_id, verdict)
    ):
        if value in FixVerdict.ALL:
            result[review_id][value] = total
    from .fix_reviews import new_findings

    for review in await db.scalars(select(FixReview).where(FixReview.id.in_(ids), FixReview.audit_task_id.is_not(None))):
        result[review.id]["new"] = len(await new_findings(db, review))
    return result


@router.get("/badge")
async def badge(
    timezone: str = Query("UTC", max_length=64), db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, Any]:
    """Pour l'icône du haut : combien d'audits prévus aujourd'hui, et le dernier problème."""
    try:
        today = local_day(_now(), timezone)
        start, end = moment(today, "00:00", timezone), moment(today + timedelta(days=1), "00:00", timezone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    visible = select(Project.id).where(Project.is_active.is_(True), accessible_projects_filter(current_user))
    schedules = await db.scalars(
        select(AuditSchedule).where(AuditSchedule.project_id.in_(visible), AuditSchedule.enabled.is_(True), AuditSchedule.next_run_at < end)
    )
    planned = sum(
        at >= aware(schedule.next_run_at)
        for schedule in schedules for at in occurrences(schedule, max(start, _now() - timedelta(minutes=1)) - timedelta(seconds=1), end - timedelta(seconds=1))
    )
    planned += await db.scalar(
        select(func.count(ScheduledRun.id)).where(ScheduledRun.project_id.in_(visible), ScheduledRun.status == RunStatus.WAITING)
    )
    problem = await db.scalar(
        select(func.max(ScheduledRun.finished_at)).where(
            ScheduledRun.project_id.in_(visible), ScheduledRun.status.in_((RunStatus.FAILED, RunStatus.MISSED)),
            ScheduledRun.finished_at >= _now() - timedelta(days=7),
        )
    )
    return {"today": planned, "problem_at": aware(problem) if problem else None}

