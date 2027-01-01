"""Quotas par utilisateur. Une limite à 0 est désactivée ; les administrateurs en sont exemptés."""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.permissions import is_system_admin
from app.models.usage import UsageEvent
from app.models.user import User
from app.models.work_queue import QueueTicket
from app.services import load

AUDIT = "audit"
INSTANT = "instant"


def _month_start() -> datetime:
    return datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _monthly_limit(kind: str) -> int:
    return settings.QUOTA_AUDITS_PER_MONTH if kind == AUDIT else settings.QUOTA_INSTANT_PER_MONTH


async def _used(db: AsyncSession, user_id: str, kind: str) -> int:
    return (
        await db.scalar(
            select(func.count(UsageEvent.id)).where(
                UsageEvent.user_id == user_id,
                UsageEvent.kind == kind,
                UsageEvent.created_at >= _month_start(),
            )
        )
        or 0
    )


async def _lock_user(db: AsyncSession, user_id: str) -> None:
    # Deux requêtes simultanées du même compte passent l'une après l'autre.
    await db.execute(select(User.id).where(User.id == user_id).with_for_update())


async def consume(db: AsyncSession, user: User, kind: str) -> None:
    """Vérifie puis réserve une unité. L'appelant valide la transaction."""
    monthly = _monthly_limit(kind)
    if is_system_admin(user) or not monthly:
        return
    await _lock_user(db, user.id)
    if await _used(db, user.id, kind) >= monthly:
        raise HTTPException(
            status_code=429, detail=f"Quota mensuel atteint ({monthly}). Il se renouvelle le 1er du mois"
        )
    db.add(UsageEvent(user_id=user.id, kind=kind))


def cap_token_budget(user: User, budget: int | None) -> int | None:
    """Borne le budget total d'un audit ; sans budget demandé, applique la borne."""
    limit = settings.QUOTA_TOKENS_PER_AUDIT
    if not limit or is_system_admin(user):
        return budget
    return min(budget or limit, limit)


async def usage_summary(db: AsyncSession, user: User) -> dict:
    exempt = is_system_admin(user)

    def limit(value: int) -> int | None:
        return None if exempt or not value else value

    return {
        "audits": {"used": await _used(db, user.id, AUDIT), "limit": limit(_monthly_limit(AUDIT))},
        "instant": {
            "used": await _used(db, user.id, INSTANT),
            "limit": limit(_monthly_limit(INSTANT)),
        },
        "concurrent_audits": {
            "used": await db.scalar(
                select(func.count(QueueTicket.id)).where(QueueTicket.user_id == user.id, QueueTicket.started_at.is_not(None))
            ),
            "limit": (await load.read(db)).audits_per_person,  # vaut pour tous, administrateurs compris
        },
        "tokens_per_audit": limit(settings.QUOTA_TOKENS_PER_AUDIT),
    }
