from sqlalchemy.ext.asyncio import AsyncSession

from app.models.administration import AdminEvent
from app.models.user import User


def record(
    db: AsyncSession, actor: User, action: str, target: str | None = None, detail: str | None = None
) -> None:
    """Ajoute une ligne dans la transaction de l'appelant : action et trace sont validées ensemble."""
    db.add(
        AdminEvent(actor_id=actor.id, actor=actor.email, action=action, target=target, detail=detail)
    )
