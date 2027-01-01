"""Suivi des corrections entre deux versions d'un projet."""

import asyncio
import os
import shutil
import tempfile
import zipfile
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api import deps
from app.core.permissions import (
    ProjectPermission,
    require_project_permission,
    require_task_mutation_permission,
)
from app.db.session import async_session_factory, get_db
from app.models.agent_task import AgentFinding, AgentTask, AgentTaskStatus
from app.models.fix_review import (
    CodeManifest,
    FixReview,
    FixReviewItem,
    FixReviewStatus,
    FixVerdict,
)
from app.models.project import Project
from app.models.user import User
from app.services import quotas, shared_model, work_queue
from app.services.archive import MAX_ARCHIVE_BYTES, ArchiveError
from app.services.audit_engine.persistence import worker_identity
from app.services.audit_engine.workspace_loader import validate_branch_name
from app.services.branding import get_brand
from app.services.fix_tracking.worker import (
    ReviewError,
    kept_findings,
    prepare_review,
    save_base_zip,
    snapshot_of,
)

router = APIRouter()

Mode = Literal["both", "fixes", "new"]
# off : aucun conteneur, même pour chercher dans le code.
SandboxScope = Literal["high", "all", "none", "off"]


class ReviewCreate(BaseModel):
    project_id: str
    base_task_id: str | None = None
    base_review_id: str | None = None
    branch_name: str | None = Field(None, max_length=255)


class ReviewStart(BaseModel):
    mode: Mode = "both"
    sandbox_scope: SandboxScope = "high"
    token_budget: int | None = Field(None, ge=1000, le=200_000_000)


class ReviewResume(BaseModel):
    token_budget: int | None = Field(None, ge=1000, le=200_000_000)


class ManualVerdict(BaseModel):
    verdict: Literal["fixed", "still_present", "needs_review"] | None
    comment: str = Field("", max_length=4000)


class ReviewSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    number: int
    base_task_id: str | None
    base_review_id: str | None
    branch_name: str | None
    source_label: str | None
    status: str
    mode: str
    sandbox_scope: str
    model_name: str | None
    token_budget: int | None
    tokens_used: int
    error_message: str | None
    audit_task_id: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


async def _review(
    db: AsyncSession, review_id: str, user: User, permission: ProjectPermission = ProjectPermission.VIEW
) -> tuple[FixReview, Project]:
    review = await db.scalar(
        select(FixReview).options(selectinload(FixReview.items)).where(FixReview.id == review_id)
        .execution_options(populate_existing=True)
    )
    if review is None:
        raise HTTPException(status_code=404, detail="Suivi introuvable")
    project, _ = await require_project_permission(
        db, review.project_id, user, permission, detail="Vous n'êtes pas autorisé à accéder à ce suivi"
    )
    return review, project


async def new_findings(db: AsyncSession, review: FixReview) -> list[AgentFinding]:
    if not review.audit_task_id:
        return []
    rows = await db.scalars(select(AgentFinding).where(AgentFinding.task_id == review.audit_task_id))
    known = review.known_findings or {}
    return [finding for finding in kept_findings(rows) if finding.id not in known]


def count(review: FixReview, new: int) -> dict[str, int]:
    verdicts = [item.final_verdict for item in review.items]
    return {
        "total": len(review.items),
        **{verdict: verdicts.count(verdict) for verdict in FixVerdict.ALL},
        "unchecked": verdicts.count(None),
        "regressions": sum(item.regression and item.final_verdict == FixVerdict.STILL_PRESENT for item in review.items),
        "new": new,
    }


def _item(item: FixReviewItem) -> dict[str, Any]:
    snapshot = item.snapshot or {}
    return {
        "id": item.id, "finding_id": item.finding_id, "status": item.status, "error_message": item.error_message,
        **{key: snapshot.get(key) for key in (
            "title", "severity", "vulnerability_type", "cwe_id", "file", "line", "function", "code", "description", "suggestion",
        )},
        "code_line": snapshot.get("code_line"),
        "previous_verdict": item.previous_verdict, "verdict": item.verdict, "final_verdict": item.final_verdict,
        "method": item.method, "reasoning": item.reasoning, "evidence": item.evidence or [],
        "remaining": item.remaining or [], "notes": item.notes or [], "test_output": item.test_output,
        "regression": item.regression, "manual_verdict": item.manual_verdict, "manual_comment": item.manual_comment,
        "manual_by": item.manual_by, "manual_at": item.manual_at,
    }


async def _detail(db: AsyncSession, review: FixReview) -> dict[str, Any]:
    found = await new_findings(db, review)
    task = await db.get(AgentTask, review.audit_task_id, populate_existing=True) if review.audit_task_id else None
    return {
        **ReviewSummary.model_validate(review).model_dump(),
        "warnings": review.warnings or [],
        "changes": review.changes,
        "counts": count(review, len(found)),
        "items": [_item(item) for item in review.items],
        "new_findings": [
            {
                "id": f.id, "task_id": f.task_id, "title": f.title, "severity": str(f.severity).lower(),
                "vulnerability_type": f.vulnerability_type, "file": f.file_path, "line": f.line_start,
                "description": f.description, "code": f.code_snippet, "suggestion": f.suggestion,
                "verified": bool(f.is_verified),
            }
            for f in found
        ],
        "audit_status": task.status if task else None,
        "queue": (await work_queue.places(db, [review.id])).get(review.id),
    }


def _launch(background: BackgroundTasks, work, review_id: str, **options) -> None:
    background.add_task(work, review_id, async_session_factory, **options)


@router.post("/", status_code=201)
async def create_review(
    body: ReviewCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> dict[str, Any]:
    """Créer un suivi et comparer les versions. Aucune IA n'est appelée avant le lancement."""
    review_id = await add_review(db, body, current_user)
    review, _ = await _review(db, review_id, current_user)
    _launch(background_tasks, prepare_review, review_id)
    return await _detail(db, review)


async def add_review(db: AsyncSession, body: ReviewCreate, current_user: User) -> str:
    """Enregistrer un suivi à préparer. Sert à l'onglet « Suivi » et au planning."""
    if bool(body.base_task_id) == bool(body.base_review_id):
        raise HTTPException(status_code=400, detail="Choisissez la version de départ")
    if body.branch_name and not validate_branch_name(body.branch_name):
        raise HTTPException(status_code=400, detail="Nom de branche non valide")
    # Le verrou du projet évite deux suivis créés par un double clic.
    project, _ = await require_project_permission(
        db, body.project_id, current_user, ProjectPermission.SCAN, for_update=True
    )
    if await db.scalar(
        select(FixReview.id).where(FixReview.project_id == project.id, FixReview.status.in_(FixReviewStatus.ACTIVE)).limit(1)
    ):
        raise HTTPException(status_code=409, detail="Un suivi est déjà ouvert pour ce projet. Terminez-le ou annulez-le d'abord.")

    task_id, entries, number = body.base_task_id, [], 2
    if body.base_review_id:
        base = await db.scalar(
            select(FixReview).options(selectinload(FixReview.items)).where(
                FixReview.id == body.base_review_id, FixReview.project_id == project.id
            )
        )
        if base is None:
            raise HTTPException(status_code=404, detail="Version de départ introuvable")
        if base.status != FixReviewStatus.COMPLETED:
            raise HTTPException(status_code=409, detail="Le suivi de départ n'est pas terminé")
        task_id, number = base.base_task_id, base.number + 1
        entries = [(item.finding_id, item.snapshot, item.final_verdict) for item in base.items]
        entries += [(f.id, snapshot_of(f), FixVerdict.STILL_PRESENT) for f in await new_findings(db, base)]
    else:
        task = await db.get(AgentTask, task_id)
        if task is None or task.project_id != project.id:
            raise HTTPException(status_code=404, detail="Version de départ introuvable")
        if task.status != AgentTaskStatus.COMPLETED:
            raise HTTPException(status_code=409, detail="L'audit de départ n'est pas terminé")
        rows = await db.scalars(select(AgentFinding).where(AgentFinding.task_id == task.id))
        entries = [(f.id, snapshot_of(f), None) for f in kept_findings(rows)]

    review = FixReview(
        project_id=project.id, base_task_id=task_id, base_review_id=body.base_review_id, number=number,
        branch_name=body.branch_name, created_by=current_user.id, owner=worker_identity(),
    )
    review.items = [
        FixReviewItem(finding_id=finding_id, snapshot=snapshot, previous_verdict=verdict, position=place)
        for place, (finding_id, snapshot, verdict) in enumerate(entries)
    ]
    db.add(review)
    await db.commit()
    return review.id


@router.get("/")
async def list_reviews(
    project_id: str = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> list[dict[str, Any]]:
    await require_project_permission(db, project_id, current_user, ProjectPermission.VIEW)
    rows = await db.scalars(
        select(FixReview).options(selectinload(FixReview.items)).where(FixReview.project_id == project_id)
        .order_by(FixReview.created_at.desc(), FixReview.number.desc()).limit(50)
    )
    return [
        {**ReviewSummary.model_validate(review).model_dump(), "counts": count(review, len(await new_findings(db, review)))}
        for review in rows
    ]


@router.post("/base-zip")
async def upload_base_zip(
    task_id: str = Form(...),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> dict[str, bool]:
    """Redonner le code de la v1, pour un audit fait avant l'arrivée du suivi. Le ZIP n'est pas gardé."""
    task = await db.get(AgentTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Tâche introuvable")
    await require_project_permission(db, task.project_id, current_user, ProjectPermission.SCAN)
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Envoyez un fichier au format ZIP")
    handle, path = tempfile.mkstemp(prefix="deepaudit-base-", suffix=".zip")
    try:
        with os.fdopen(handle, "wb") as target:
            await asyncio.to_thread(shutil.copyfileobj, file.file, target)
        if os.path.getsize(path) > MAX_ARCHIVE_BYTES:
            raise HTTPException(status_code=400, detail="La taille du fichier ne peut pas dépasser 500 Mo")
        try:
            exact = await save_base_zip(db, task, path)
        except (ReviewError, ArchiveError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
            raise HTTPException(status_code=400, detail="Ce fichier ZIP est illisible") from exc
    finally:
        os.unlink(path)
    return {"exact": exact}


@router.get("/{review_id}")
async def get_review(
    review_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, Any]:
    review, _ = await _review(db, review_id, current_user)
    return await _detail(db, review)


async def mark_running(db: AsyncSession, review_id: str, statuses: tuple[str, ...], *conditions, **values) -> bool:
    """Réserver un suivi pour un nouveau passage. Ce qui est déjà vérifié reste."""
    done = await db.execute(
        update(FixReview).where(FixReview.id == review_id, FixReview.status.in_(statuses), *conditions).values(
            status=FixReviewStatus.RUNNING, owner=worker_identity(), run_id=None, error_message=None, completed_at=None, **values,
        )
    )
    return bool(done.rowcount)


async def _start(db: AsyncSession, review: FixReview, statuses: tuple[str, ...], **values) -> None:
    if not await mark_running(db, review.id, statuses, **values):
        await db.rollback()
        raise HTTPException(status_code=409, detail="Ce suivi ne peut pas être lancé maintenant")


async def _queue(db: AsyncSession, background: BackgroundTasks, review: FixReview, user: User, **options) -> None:
    await work_queue.enqueue(db, work_queue.REVIEW, review.id, project_id=review.project_id, user_id=user.id, **options)
    await db.commit()
    background.add_task(work_queue.run_waiting)


@router.post("/{review_id}/start")
async def start_review(
    review_id: str,
    body: ReviewStart,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> dict[str, Any]:
    review, _ = await _review(db, review_id, current_user, ProjectPermission.SCAN)
    await begin_review(db, review, current_user, body)
    await _queue(db, background_tasks, review, current_user)
    review, _ = await _review(db, review_id, current_user)
    return await _detail(db, review)


async def begin_review(db: AsyncSession, review: FixReview, current_user: User, body: ReviewStart) -> None:
    """Vérifier les choix et réserver le suivi. L'appelant valide la transaction, puis le met dans la file ou lance `run_review`."""
    changes = review.changes or {}
    if review.status != FixReviewStatus.READY:
        raise HTTPException(status_code=409, detail="Ce suivi ne peut pas être lancé maintenant")
    if changes.get("same_code"):
        raise HTTPException(status_code=409, detail="Aucun changement depuis la version de départ : envoyez d'abord la nouvelle version")
    if body.mode != "fixes" and not changes.get("known"):
        raise HTTPException(status_code=409, detail="La version de départ est inconnue : redonnez son ZIP pour auditer les nouveautés")
    if body.mode == "fixes" and not review.items:
        raise HTTPException(status_code=409, detail="Il n'y a aucune ancienne faille à vérifier")
    await shared_model.require(db, current_user.id)
    await quotas.consume(db, current_user, quotas.AUDIT)
    if body.mode == "new":
        for item in review.items:
            item.status = "skipped"
    await _start(
        db, review, (FixReviewStatus.READY,), mode=body.mode, sandbox_scope=body.sandbox_scope,
        token_budget=quotas.cap_token_budget(current_user, body.token_budget) or None,
    )


@router.post("/{review_id}/resume")
async def resume_review(
    review_id: str,
    background_tasks: BackgroundTasks,
    body: ReviewResume | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> dict[str, Any]:
    """Reprendre ce qui manque. Les failles déjà vérifiées ne sont pas refaites."""
    review, _ = await _review(db, review_id, current_user, ProjectPermission.SCAN)
    if not review.started_at:
        raise HTTPException(status_code=409, detail="Ce suivi n'a jamais été lancé : créez-en un nouveau")
    await shared_model.require(db, current_user.id)
    values = {}
    if body and body.token_budget:
        # Le nouveau budget s'ajoute à ce qui a déjà été dépensé.
        values["token_budget"] = (review.tokens_used or 0) + (quotas.cap_token_budget(current_user, body.token_budget) or 0)
    await _start(
        db, review, (FixReviewStatus.FAILED, FixReviewStatus.CANCELLED, FixReviewStatus.COMPLETED), **values
    )
    await _queue(db, background_tasks, review, current_user)
    review, _ = await _review(db, review_id, current_user)
    return await _detail(db, review)


@router.post("/{review_id}/cancel")
async def cancel_review(
    review_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, Any]:
    review, _ = await _review(db, review_id, current_user)
    await require_task_mutation_permission(db, review.project_id, review.created_by, current_user)
    done = await db.execute(
        update(FixReview).where(FixReview.id == review_id, FixReview.status.in_(FixReviewStatus.ACTIVE)).values(
            status=FixReviewStatus.CANCELLED, run_id=None, completed_at=datetime.now(UTC)
        )
    )
    if done.rowcount:
        await db.execute(
            update(FixReviewItem).where(FixReviewItem.review_id == review_id, FixReviewItem.status == "running")
            .values(status="pending")
        )
    await work_queue.withdraw(db, review_id)
    await db.commit()
    review, _ = await _review(db, review_id, current_user)
    return await _detail(db, review)


@router.delete("/{review_id}")
async def delete_review(
    review_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(deps.get_current_user)
) -> dict[str, str]:
    """Supprimer un suivi. L'audit des nouveautés reste dans les tâches du projet."""
    review, _ = await _review(db, review_id, current_user)
    await require_task_mutation_permission(db, review.project_id, review.created_by, current_user)
    if review.status == FixReviewStatus.RUNNING:
        raise HTTPException(status_code=409, detail="Arrêtez d'abord ce suivi")
    await remove_review(db, review)
    await db.commit()
    return {"message": "Suivi supprimé"}


async def remove_review(db: AsyncSession, review: FixReview) -> None:
    if manifest := await db.get(CodeManifest, review.id):
        await db.delete(manifest)
    await db.delete(review)


@router.post("/{review_id}/items/{item_id}/retry")
async def retry_item(
    review_id: str,
    item_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> dict[str, Any]:
    """Revérifier une seule faille, sur la même version du code."""
    review, _ = await _review(db, review_id, current_user, ProjectPermission.SCAN)
    if not any(item.id == item_id for item in review.items):
        raise HTTPException(status_code=404, detail="Faille introuvable dans ce suivi")
    if not review.started_at:
        raise HTTPException(status_code=409, detail="Ce suivi n'a pas encore été lancé")
    await shared_model.require(db, current_user.id)
    await _start(db, review, (FixReviewStatus.FAILED, FixReviewStatus.CANCELLED, FixReviewStatus.COMPLETED))
    await _queue(db, background_tasks, review, current_user, only_item=item_id)
    review, _ = await _review(db, review_id, current_user)
    return await _detail(db, review)


@router.patch("/{review_id}/items/{item_id}")
async def set_manual_verdict(
    review_id: str,
    item_id: str,
    body: ManualVerdict,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> dict[str, Any]:
    """L'avis de l'humain passe devant celui de l'IA, qui reste visible."""
    review, _ = await _review(db, review_id, current_user, ProjectPermission.TRIAGE)
    item = next((item for item in review.items if item.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Faille introuvable dans ce suivi")
    comment = body.comment.strip()
    if body.verdict and not comment:
        raise HTTPException(status_code=400, detail="Ajoutez un commentaire pour expliquer ce changement")
    item.manual_verdict = body.verdict
    item.manual_comment = comment if body.verdict else None
    item.manual_by = (current_user.full_name or current_user.email) if body.verdict else None
    item.manual_at = datetime.now(UTC) if body.verdict else None
    await db.commit()
    return _item(item)


@router.get("/{review_id}/report")
async def report(
    review_id: str,
    locale: str = "fr",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Response:
    from app.services.fix_tracking import report as fix_report

    review, project = await _review(db, review_id, current_user)
    if not review.started_at:
        raise HTTPException(status_code=409, detail="Ce suivi n'a pas encore été lancé")
    author = await db.get(User, review.created_by)
    base = await db.get(FixReview, review.base_review_id) if review.base_review_id else None
    task = await db.get(AgentTask, review.base_task_id) if review.base_task_id else None
    pdf = await asyncio.to_thread(
        fix_report.generate, review, project, await new_findings(db, review),
        author=(author.full_name or author.email) if author else "",
        base_date=(base.completed_at if base else task.completed_at if task else None),
        locale=locale, brand=await get_brand(db),
    )
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="suivi-v{review.number}-{review.id[:8]}.pdf"'},
    )
