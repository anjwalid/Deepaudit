"""Nom et logo, journal d'administration, activité d'un compte."""

import asyncio
from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ValidationInfo, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import deps
from app.db.session import get_db
from app.models import AgentTask, AuditTask, Project, User
from app.models.administration import AdminEvent, Branding
from app.services import admin_log, branding, quotas

router = APIRouter()


Align = Literal["left", "center", "right"]


class BrandingResponse(BaseModel):
    name: str
    show_name: bool
    logo: str | None
    icon: str | None
    tab_name: str | None
    menu_align: Align
    login_align: Align
    report_align: Align
    logo_size: Literal["small", "medium", "large"]
    logo_white_background: bool


class BrandingUpdate(BaseModel):
    name: str
    show_name: bool = True
    # Absents, ces réglages gardent leur valeur.
    tab_name: str | None = None
    menu_align: Align | None = None
    login_align: Align | None = None
    report_align: Align | None = None
    logo_size: Literal["small", "medium", "large"] | None = None
    logo_white_background: bool | None = None

    @field_validator("name", "tab_name")
    @classmethod
    def validate_name(cls, value: str | None, info: ValidationInfo) -> str | None:
        value = " ".join((value or "").split())
        if not value and info.field_name == "tab_name":
            return None  # l'onglet reprend le nom de l'application
        if not 1 <= len(value) <= 40:
            raise ValueError("Le nom doit contenir entre 1 et 40 caractères")
        if not value.isprintable() or any(char in value for char in "<>"):
            raise ValueError("Le nom contient des caractères non autorisés")
        return value


def _response(brand: branding.Brand | Branding) -> BrandingResponse:
    def image(data: str | None) -> str | None:
        return f"data:image/png;base64,{data}" if data else None

    kept = {name: getattr(brand, name) for name in BrandingResponse.model_fields if name not in ("logo", "icon")}
    return BrandingResponse(**kept, logo=image(brand.logo_png), icon=image(brand.icon_png))


async def _row_for_change(db: AsyncSession) -> Branding:
    row = await db.get(Branding, 1, with_for_update=True)
    if row is None:
        row = Branding(id=1, **asdict(branding.Brand()))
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
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None or field == "tab_name":
            setattr(row, field, value)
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


@router.put("/branding/icon", response_model=BrandingResponse)
async def upload_icon(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> Any:
    """L'icône de l'onglet du navigateur, indépendante du logo."""
    content = await file.read(branding.MAX_UPLOAD_BYTES + 1)
    icon = await asyncio.to_thread(branding.encode_icon, content)
    row = await _row_for_change(db)
    row.icon_png = icon
    admin_log.record(db, current_user, "branding.icon")
    await db.commit()
    return _response(row)


@router.delete("/branding/icon", response_model=BrandingResponse)
async def remove_icon(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_admin),
) -> Any:
    row = await _row_for_change(db)
    row.icon_png = None
    admin_log.record(db, current_user, "branding.icon_removed")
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
