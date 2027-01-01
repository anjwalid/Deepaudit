"""Les limites de charge et l'état du modèle d'IA."""

from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.work_queue import LoadSettings

MAX_PARALLEL = MAX_AGENTS = 16
MAX_GAP_MS = 60_000


def _default() -> LoadSettings:
    """Tant qu'un administrateur n'a rien choisi."""
    return LoadSettings(
        id=1, parallel_audits=2, audits_per_person=min(settings.QUOTA_CONCURRENT_AUDITS, MAX_PARALLEL) or 1, agents_per_audit=6,
        scan_requests=min(max(1, settings.LLM_CONCURRENCY), MAX_AGENTS), scan_gap_ms=min(max(0, settings.LLM_GAP_MS), MAX_GAP_MS),
    )


async def read(db: AsyncSession) -> LoadSettings:
    return await db.get(LoadSettings, 1, populate_existing=True) or _default()


async def row(db: AsyncSession) -> LoadSettings:
    """La ligne à modifier, verrouillée. L'appelant valide la transaction."""
    if await db.get(LoadSettings, 1) is None:
        try:
            async with db.begin_nested():
                db.add(_default())
        except IntegrityError:
            pass  # une autre requête vient de la créer
    return await db.get(LoadSettings, 1, with_for_update=True, populate_existing=True)


async def record_model(db: AsyncSession, now: datetime | None, problem: str | None = None) -> None:
    """Noter que le modèle répond, ou pourquoi il ne répond pas. `now` absent : à vérifier au prochain lancement."""
    saved = await row(db)
    saved.model_checked_at = now
    saved.model_down_since = (saved.model_down_since or now) if problem else None
    saved.model_problem = problem
