"""La charge : combien d'audits à la fois, qui attend, et le modèle répond-il. Tous lisent, un administrateur règle."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.models.project import Project
from app.models.user import User
from app.models.work_queue import QueueTicket
from app.services import admin_log, load, work_queue

router = APIRouter()


class LoadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parallel_audits: int = Field(ge=1, le=load.MAX_PARALLEL)
    audits_per_person: int | None = Field(ge=1, le=load.MAX_PARALLEL)
    agents_per_audit: int = Field(ge=1, le=load.MAX_AGENTS)
    scan_requests: int = Field(ge=1, le=load.MAX_AGENTS)
    scan_gap_ms: int = Field(ge=0, le=load.MAX_GAP_MS)


class LoadResponse(BaseModel):
    parallel_audits: int
    audits_per_person: int | None
    agents_per_audit: int
    scan_requests: int
    scan_gap_ms: int
    running: int
    waiting: int
    model_down_since: datetime | None


class TicketResponse(BaseModel):
    id: str
    kind: str
    work_id: str
    project: str
    person: str
    queued_at: datetime
    started_at: datetime | None


class QueueResponse(BaseModel):
    items: list[TicketResponse]
    model_down_since: datetime | None
    model_problem: str | None


async def _describe(db: AsyncSession) -> LoadResponse:
    limits = await load.read(db)
    running = await db.scalar(select(func.count(QueueTicket.id)).where(QueueTicket.started_at.is_not(None)))
    total = await db.scalar(select(func.count(QueueTicket.id)))
    return LoadResponse(
        parallel_audits=limits.parallel_audits, audits_per_person=limits.audits_per_person, agents_per_audit=limits.agents_per_audit,
        scan_requests=limits.scan_requests, scan_gap_ms=limits.scan_gap_ms,
        running=running, waiting=total - running, model_down_since=limits.model_down_since,
    )


@router.get("", response_model=LoadResponse)
async def get_load(
    db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> LoadResponse:
    return await _describe(db)


@router.put("", response_model=LoadResponse)
async def update_load(
    body: LoadUpdate, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> LoadResponse:
    """Baisser une limite n'arrête rien : les audits en cours finissent, les suivants attendent."""
    limits = await load.row(db)
    for field, value in body.model_dump().items():
        setattr(limits, field, value)
    person = body.audits_per_person or "∞"
    admin_log.record(db, current_user, "load.update", detail=f"{body.parallel_audits} / {person} / {body.agents_per_audit} / {body.scan_requests} / {body.scan_gap_ms} ms")
    await db.commit()
    background_tasks.add_task(work_queue.run_waiting)
    return await _describe(db)


@router.get("/queue", response_model=QueueResponse)
async def get_queue(
    db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_admin)
) -> dict[str, Any]:
    """Les audits en cours, puis ceux qui attendent, dans l'ordre de passage."""
    rows = await db.execute(
        select(QueueTicket, Project.name, User.full_name, User.email)
        .join(Project, Project.id == QueueTicket.project_id).join(User, User.id == QueueTicket.user_id)
        .order_by(QueueTicket.started_at.is_(None), QueueTicket.rank.desc(), QueueTicket.queued_at, QueueTicket.id)
    )
    state = await load.read(db)
    return {
        "items": [
            TicketResponse(
                id=ticket.id, kind=ticket.kind, work_id=ticket.work_id, project=project, person=name or email,
                queued_at=ticket.queued_at, started_at=ticket.started_at,
            )
            for ticket, project, name, email in rows
        ],
        "model_down_since": state.model_down_since, "model_problem": state.model_problem,
    }


@router.post("/queue/{ticket_id}/first", response_model=QueueResponse)
async def move_first(
    ticket_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_admin)
) -> dict[str, Any]:
    ticket = await work_queue.move_first(db, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=409, detail="Cet audit a déjà démarré ou a quitté la file")
    project = await db.get(Project, ticket.project_id)
    admin_log.record(db, current_user, "load.first", target=project.name if project else None)
    await db.commit()
    return await get_queue(db, current_user)
