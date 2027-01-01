"""La file unique des audits, lancés à la main ou par le planning.

Chaque lancement dépose un billet. `start_waiting` fait partir les suivants tant que les limites le permettent :
au lancement, à la fin de chaque audit, et toutes les 30 secondes. Les billets sont en base : un redémarrage
ne les perd pas, et plusieurs serveurs se partagent la même file.

Si le modèle d'IA ne répond pas, rien ne part. Il est réessayé toutes les 5 minutes ; après 6 heures, on abandonne.
"""

import asyncio
import logging
import os
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import async_session_factory
from app.models.agent_task import AgentTask, AgentTaskStatus
from app.models.audit import AuditTask
from app.models.schedule import RunStatus, ScheduledRun
from app.models.work_queue import QueueTicket
from app.services import load, shared_model
from app.services.audit_engine import persistence
from app.services.llm.connection_test import test_connection

from .kinds import AUDIT, KINDS, PLANNED, REPOSITORY_SCAN, REVIEW, ZIP_SCAN

__all__ = ["AUDIT", "PLANNED", "REPOSITORY_SCAN", "REVIEW", "ZIP_SCAN", "close_lost", "enqueue", "move_first", "places",
           "run_waiting", "start_waiting", "waiting_works", "withdraw"]

logger = logging.getLogger(__name__)

CHECK_EVERY = timedelta(minutes=5)
GIVE_UP_AFTER = timedelta(hours=6)
MAX_WAITING_PER_PERSON = 10
MAX_RETRIES = 5
GIVEN_UP = "Le modèle d'IA n'a pas répondu pendant 6 heures. Relancez quand il fonctionne."
_LOCK = 0x46494C4541554449 >> 1
_mine: set[str] = set()  # billets pris par ce serveur
_tasks: set[asyncio.Task] = set()  # asyncio ne garde pas lui-même les tâches


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _waiting():
    """Les billets en attente, dans l'ordre de passage."""
    return select(QueueTicket).where(QueueTicket.started_at.is_(None)).order_by(
        QueueTicket.rank.desc(), QueueTicket.queued_at, QueueTicket.id
    )


def waiting_works():
    """Les travaux en attente : ils ne sont pas perdus après un redémarrage."""
    return select(QueueTicket.work_id).where(QueueTicket.started_at.is_(None))


# ---------- Entrer et sortir de la file ----------


async def enqueue(
    db: AsyncSession, kind: str, work_id: str, *, project_id: str, user_id: str, queued_at: datetime | None = None, **options
) -> None:
    """Déposer un billet. L'appelant valide la transaction, puis appelle `run_waiting`."""
    if kind != PLANNED:
        mine = select(func.count(QueueTicket.id)).where(
            QueueTicket.user_id == user_id, QueueTicket.started_at.is_(None), QueueTicket.kind != PLANNED
        )
        if await db.scalar(mine) >= MAX_WAITING_PER_PERSON:
            raise HTTPException(
                status_code=429, detail=f"Vous avez déjà {MAX_WAITING_PER_PERSON} audits en attente. Attendez qu'un audit démarre"
            )
    db.add(QueueTicket(
        kind=kind, work_id=work_id, project_id=project_id, user_id=user_id, options=options, queued_at=queued_at or datetime.now(UTC)
    ))


async def withdraw(db: AsyncSession, *work_ids: str) -> None:
    """Retirer de la file ce qui n'a pas encore démarré."""
    await db.execute(delete(QueueTicket).where(QueueTicket.work_id.in_(work_ids), QueueTicket.started_at.is_(None)))


async def move_first(db: AsyncSession, ticket_id: str) -> QueueTicket | None:
    ticket = await db.scalar(_waiting().where(QueueTicket.id == ticket_id))
    if ticket:
        ticket.rank = (await db.scalar(select(func.max(QueueTicket.rank)).where(QueueTicket.started_at.is_(None))) or 0) + 1
    return ticket


async def places(db: AsyncSession, work_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """Pour chaque travail en attente : combien passent avant, et si c'est le modèle qui bloque."""
    wanted = set(work_ids)
    if not wanted:
        return {}
    order = [ticket.work_id for ticket in await db.scalars(_waiting())]
    if not wanted.intersection(order):
        return {}
    down = (await load.read(db)).model_down_since is not None
    return {work_id: {"ahead": ahead, "model_down": down} for ahead, work_id in enumerate(order) if work_id in wanted}


# ---------- Le modèle d'IA répond-il ? ----------


async def probe(session_factory: Callable) -> str | None:
    """Poser une vraie question au modèle. Rend la raison s'il ne répond pas."""
    async with session_factory() as db:
        config, key_lost = await shared_model.read(db)
    if not shared_model.is_usable(config):
        return shared_model.KEY_LOST if key_lost else shared_model.NOT_CONFIGURED
    result = await test_connection(config)
    return None if result.success else result.message


async def _check_model(session_factory: Callable, now: datetime) -> bool:
    problem = await probe(session_factory)
    async with session_factory() as db:
        await load.record_model(db, now, problem)
        await db.commit()
    if problem:
        logger.warning("Le modèle d'IA ne répond pas, les audits attendent : %s", problem)
    return problem is None


async def _model_ready(session_factory: Callable, now: datetime) -> bool:
    async with session_factory() as db:
        state = await load.read(db)
        down, checked = state.model_down_since is not None, state.model_checked_at
        if not down and await db.scalar(_waiting().limit(1)) is None:
            return True  # rien à lancer : inutile de déranger le modèle
    if checked and now - aware(checked) < CHECK_EVERY:
        return not down
    return await _check_model(session_factory, now)


async def _give_up(session_factory: Callable, now: datetime) -> None:
    async with session_factory() as db:
        down = (await load.read(db)).model_down_since
        for ticket in (await db.scalars(_waiting())).all() if down else ():
            if now - max(aware(down), aware(ticket.queued_at)) >= GIVE_UP_AFTER:
                await KINDS[ticket.kind].abandon(db, ticket.work_id, GIVEN_UP)
                await db.delete(ticket)
        await db.commit()


# ---------- Faire partir les suivants ----------


async def _admit(session_factory: Callable, now: datetime) -> QueueTicket | None:
    """Réserver le premier billet qui peut partir sans dépasser les limites."""
    from app.services.planning.runner import project_is_busy

    async with session_factory() as db:
        if db.get_bind().dialect.name == "postgresql":
            await db.execute(select(func.pg_advisory_xact_lock(_LOCK)))  # un seul serveur à la fois
        limits = await load.read(db)
        active = (await db.scalars(select(QueueTicket).where(QueueTicket.started_at.is_not(None)))).all()
        if len(active) >= limits.parallel_audits:
            return None
        people, works = Counter(ticket.user_id for ticket in active), {ticket.work_id for ticket in active}
        for ticket in (await db.scalars(_waiting())).all():
            if limits.audits_per_person and people[ticket.user_id] >= limits.audits_per_person:
                continue  # la personne suivante n'attend pas à cause d'elle
            if ticket.work_id in works:
                continue  # l'arrêt précédent du même audit n'est pas fini
            if ticket.kind == PLANNED and (not settings.PLANNING_ENABLED or await project_is_busy(db, ticket.project_id)):
                continue
            if ticket.kind == PLANNED and not (await db.execute(
                update(ScheduledRun).where(ScheduledRun.id == ticket.work_id, ScheduledRun.status == RunStatus.WAITING)
                .values(status=RunStatus.RUNNING, started_at=now, owner=persistence.worker_identity(), reason=None)
            )).rowcount:
                await db.delete(ticket)  # retiré du calendrier entre-temps
                continue
            # Un autre serveur a pu le prendre entre la lecture et ici.
            taken = await db.execute(
                update(QueueTicket).where(QueueTicket.id == ticket.id, QueueTicket.started_at.is_(None))
                .values(started_at=now, owner=persistence.worker_identity())
            )
            if not taken.rowcount:
                continue
            _mine.add(ticket.id)
            await db.commit()
            return ticket
        await db.commit()
    return None


async def _work(ticket: QueueTicket, session_factory: Callable) -> None:
    try:
        await KINDS[ticket.kind].run(ticket, session_factory)
    except asyncio.CancelledError:
        raise  # le serveur s'arrête : le billet sera fermé au redémarrage
    except Exception as error:
        logger.exception("Travail %s (%s) en échec", ticket.work_id, ticket.kind)
        async with session_factory() as db:
            await KINDS[ticket.kind].abandon(db, ticket.work_id, str(error).strip()[:500] or type(error).__name__)
            await db.commit()
    try:
        await _close(ticket, session_factory)
    finally:
        _mine.discard(ticket.id)  # un billet mal fermé sera repris par `close_lost`
    await start_waiting(session_factory)


async def _close(ticket: QueueTicket, session_factory: Callable) -> None:
    """Fermer le billet, ou le remettre en tête si l'audit s'est arrêté parce que le modèle est tombé."""
    kind = KINDS[ticket.kind]
    async with session_factory() as db:
        stopped = ticket.retries < MAX_RETRIES and await kind.stopped(db, ticket.work_id)
    fell = stopped and not await _check_model(session_factory, datetime.now(UTC))
    async with session_factory() as db:
        if fell and await kind.resume(db, ticket.work_id):
            options = {"resume": True} if ticket.kind == AUDIT else ticket.options
            await db.execute(update(QueueTicket).where(QueueTicket.id == ticket.id).values(
                started_at=None, owner=None, options=options, rank=QueueTicket.rank + 1, retries=QueueTicket.retries + 1,
            ))
        else:
            await db.execute(delete(QueueTicket).where(QueueTicket.id == ticket.id))
        await db.commit()


async def start_waiting(session_factory: Callable, now: datetime | None = None) -> list[asyncio.Task]:
    """Faire partir tout ce qui peut partir. Rend les travaux démarrés."""
    now = now or datetime.now(UTC)
    if not await _model_ready(session_factory, now):
        await _give_up(session_factory, now)
        return []
    started = []
    while ticket := await _admit(session_factory, now):
        work = asyncio.create_task(_work(ticket, session_factory))
        _tasks.add(work)
        work.add_done_callback(_tasks.discard)
        started.append(work)
    return started


async def run_waiting() -> None:
    """Pour une tâche de fond, après un lancement : démarrer, puis attendre la fin de ce qu'on a démarré."""
    await asyncio.gather(*await start_waiting(async_session_factory), return_exceptions=True)


# ---------- Après un redémarrage ----------


async def owner_alive(db: AsyncSession, owner: dict | None) -> bool:
    """Le serveur qui a pris ce travail tourne-t-il encore ?"""
    instance = (owner or {}).get("worker_instance")
    if not isinstance(instance, int) or instance == persistence.worker_instance_id():
        return False
    if db.get_bind().dialect.name == "postgresql":
        return not await db.scalar(select(func.pg_try_advisory_xact_lock(instance)))
    return (owner or {}).get("worker_pid") != os.getpid()


async def close_lost(db: AsyncSession) -> None:
    """Libérer les places prises par un serveur disparu. Ce qui n'avait pas vraiment commencé reprend sa place."""
    for ticket in list(await db.scalars(select(QueueTicket).where(QueueTicket.started_at.is_not(None)))):
        if ticket.id in _mine or await owner_alive(db, ticket.owner):
            continue
        model = {AUDIT: AgentTask, ZIP_SCAN: AuditTask, REPOSITORY_SCAN: AuditTask}.get(ticket.kind)
        work = await db.get(model, ticket.work_id) if model else None
        if work is not None and work.status == AgentTaskStatus.PENDING:
            ticket.started_at = ticket.owner = None
        else:
            await db.delete(ticket)
