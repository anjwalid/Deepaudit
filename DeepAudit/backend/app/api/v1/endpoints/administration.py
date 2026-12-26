"""Nom et logo, journal d'administration, activité d'un compte."""

import asyncio
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.models import AgentTask, AuditTask, Project, User
from app.models.administration import AdminEvent, Branding
from app.services import admin_log, branding, quotas

router = APIRouter()


class BrandingResponse(BaseModel):
    name: str
    show_name: bool
    logo: str | None


class BrandingUpdate(BaseModel):
    name: str
    show_name: bool = True

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not 1 <= len(value) <= 40:
            raise ValueError("Le nom doit contenir entre 1 et 40 caractères")
        if not value.isprintable() or any(char in value for char in "<>"):
            raise ValueError("Le nom contient des caractères non autorisés")
        return value


def _response(brand: branding.Brand | Branding) -> BrandingResponse:
    logo = f"data:image/png;base64,{brand.logo_png}" if brand.logo_png else None
    return BrandingResponse(name=brand.name, show_name=brand.show_name, logo=logo)


async def _row_for_change(db: AsyncSession) -> Branding:
    row = await db.get(Branding, 1, with_for_update=True)
    if row is None:
        row = Branding(id=1, name=branding.DEFAULT_NAME, show_name=True)
        db.add(row)
    return row


@router.get("/branding", response_model=BrandingResponse)
async def read_branding(db: AsyncSession = Depends(get_db)) -> Any:
    """Public : la page de connexion en a besoin."""
    return _response(await branding.get_brand(db))


@router.put("/branding", response_model=BrandingResponse)
async def update_branding(
    body: BrandingUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> Any:
    row = await _row_for_change(db)
    row.name, row.show_name = body.name, body.show_name
    admin_log.record(db, current_user, "branding.update", body.name)
    await db.commit()
    return _response(row)


@router.put("/branding/logo", response_model=BrandingResponse)
async def upload_logo(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> Any:
    content = await file.read(branding.MAX_UPLOAD_BYTES + 1)
    logo = await asyncio.to_thread(branding.encode_logo, content)
    row = await _row_for_change(db)
    row.logo_png = logo
    admin_log.record(db, current_user, "branding.logo")
    await db.commit()
    return _response(row)


@router.delete("/branding/logo", response_model=BrandingResponse)
async def remove_logo(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> Any:
    row = await _row_for_change(db)
    row.logo_png = None
    admin_log.record(db, current_user, "branding.logo_removed")
    await db.commit()
    return _response(row)


class AdminEventItem(BaseModel):
    id: str
    actor: str
    action: str
    target: str | None
    detail: str | None
    created_at: datetime


class AdminEventPage(BaseModel):
    items: list[AdminEventItem]
    total: int


@router.get("/admin/events", response_model=AdminEventPage)
async def read_admin_events(
    skip: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> Any:
    rows = await db.scalars(
        select(AdminEvent)
        .order_by(AdminEvent.created_at.desc(), AdminEvent.id)
        .offset(skip)
        .limit(limit)
    )
    return {
        "items": [AdminEventItem.model_validate(row, from_attributes=True) for row in rows],
        "total": await db.scalar(select(func.count(AdminEvent.id))),
    }


@router.get("/admin/users/{user_id}/activity")
async def read_user_activity(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> Any:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")

    async def count(model, column, *filters) -> int:
        return await db.scalar(select(func.count(model.id)).where(column == user_id, *filters)) or 0

    audits = [await count(model, model.created_by) for model in (AgentTask, AuditTask)]
    return {
        "projects": await count(Project, Project.owner_id),
        "audits": sum(audits),
        "usage": await quotas.usage_summary(db, user),
    }
