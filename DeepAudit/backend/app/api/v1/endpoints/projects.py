import asyncio
import json
import logging
import os
import shutil
import uuid
import zipfile
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from app.api import deps
from app.core.config import settings
from app.core.encryption import (
    SENSITIVE_LLM_FIELDS,
    SENSITIVE_OTHER_FIELDS,
    decrypt_config,
    decrypt_sensitive_data,
)
from app.core.permissions import (
    ProjectPermission,
    accessible_projects_filter,
    compute_project_capabilities,
    is_system_admin,
    require_project_permission,
    resolve_project_role,
    user_has_project_permission_by_id,
)
from app.db.session import AsyncSessionLocal, get_db
from app.models.agent_task import AgentFinding, AgentTask, AgentTaskStatus
from app.models.audit import AuditIssue, AuditTask
from app.models.project import Project, ProjectMember
from app.models.user import User
from app.models.user_config import UserConfig
from app.services import quotas
from app.services.archive import MAX_ARCHIVE_BYTES
from app.services.audit_engine.workspace_loader import cleanup_workspace, load_project_workspace
from app.services.fix_tracking.worker import keep_current_zip
from app.services.git_ssh_service import GitSSHOperations
from app.services.languages import save_project_languages
from app.services.linguist import analyze_archive, analyze_folder
from app.services.scanner import (
    get_bitbucket_branches,
    get_bitbucket_files,
    get_gitblit_branches,
    get_gitblit_files,
    get_gitea_branches,
    get_gitea_files,
    get_github_branches,
    get_github_files,
    get_gitlab_branches,
    get_gitlab_files,
    is_text_file,
    scan_repo_task,
    should_exclude,
)
from app.services.zip_storage import (
    delete_project_zip,
    get_project_zip_meta,
    is_valid_project_id,
    open_project_zip,
    save_project_zip,
)
from app.utils.async_utils import prepare_in_thread
from app.utils.git_transport import validate_git_url
from app.utils.repo_utils import repository_token

logger = logging.getLogger(__name__)
# Deux téléchargements de dépôt à la fois au plus pour la détection.
_language_slots = asyncio.Semaphore(2)
router = APIRouter()


async def _require_git_url(url: str | None, repo_type: str | None) -> None:
    if not await asyncio.to_thread(validate_git_url, url, repo_type):
        raise HTTPException(status_code=400, detail="URL de dépôt non valide ou non autorisée")


# Schemas
class ProjectCreate(BaseModel):
    name: str
    source_type: str | None = "repository"  # 'repository' 或 'zip'
    repository_url: str | None = None
    repository_type: str | None = "other"  # github, gitlab, other
    description: str | None = None
    default_branch: str | None = "main"
    programming_languages: list[str] | None = None


class ProjectUpdate(BaseModel):
    name: str | None = None
    source_type: str | None = None
    repository_url: str | None = None
    repository_type: str | None = None
    description: str | None = None
    default_branch: str | None = None
    programming_languages: list[Annotated[str, Field(min_length=1, max_length=60)]] | None = Field(None, max_length=50)
    languages_manual: bool | None = None


class OwnerSchema(BaseModel):
    id: str
    email: str | None = None
    full_name: str | None = None
    avatar_url: str | None = None
    role: str | None = None

    class Config:
        from_attributes = True


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: str | None = None
    source_type: str | None = "repository"  # 'repository' 或 'zip'
    repository_url: str | None = None
    repository_type: str | None = None  # github, gitlab, other
    default_branch: str | None = None
    programming_languages: str | None = None
    languages_manual: bool | None = False
    language_report: str | None = None
    owner_id: str
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None
    owner: OwnerSchema | None = None
    current_user_role: str | None = None
    capabilities: dict[str, bool] | None = None

    class Config:
        from_attributes = True


def _serialize_project(project: Project, effective_role: str | None) -> ProjectResponse:
    response = ProjectResponse.model_validate(project)
    response.current_user_role = effective_role
    response.capabilities = compute_project_capabilities(effective_role)
    return response


class StatsResponse(BaseModel):
    total_projects: int
    active_projects: int
    total_tasks: int
    completed_tasks: int
    total_issues: int
    resolved_issues: int
    avg_quality_score: float = 0.0


@router.post("/", response_model=ProjectResponse)
async def create_project(
    *,
    db: AsyncSession = Depends(get_db),
    project_in: ProjectCreate,
    current_user: User = Depends(deps.get_current_user),
    background_tasks: BackgroundTasks = None,
) -> Any:
    """
    Create new project.
    """

    # 根据 source_type 设置默认值
    source_type = project_in.source_type or "repository"
    if source_type == "repository" and project_in.repository_url is not None:
        await _require_git_url(project_in.repository_url, project_in.repository_type)

    project = Project(
        name=project_in.name,
        source_type=source_type,
        repository_url=project_in.repository_url if source_type == "repository" else None,
        repository_type=project_in.repository_type or "other"
        if source_type == "repository"
        else "other",
        description=project_in.description,
        default_branch=project_in.default_branch or "main",
        programming_languages=json.dumps(project_in.programming_languages or []),
        owner_id=current_user.id,
    )
    db.add(project)
    await db.commit()
    await db.refresh(
        project, attribute_names=["id", "created_at", "updated_at", "is_active", "owner"]
    )
    if background_tasks is not None and project.repository_url:
        background_tasks.add_task(_detect_project_languages, project.id, current_user.id)
    return _serialize_project(project, "owner")


@router.get("/", response_model=list[ProjectResponse])
async def read_projects(
    db: AsyncSession = Depends(get_db),
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    include_deleted: bool = False,
    current_user: User = Depends(deps.get_current_user),
    search: Annotated[str | None, Query()] = None,
    source_type: Annotated[str | None, Query()] = None,
    response: Response = None,
    scope: Annotated[Literal["mine", "all"], Query()] = "all",
) -> Any:
    """
    Retrieve projects for current user.
    """
    filters = [accessible_projects_filter(current_user, scope=scope)]
    if not include_deleted:
        filters.append(Project.is_active.is_(True))
    elif not is_system_admin(current_user):
        # include_deleted must not expose another owner's recycle bin.
        filters.append(or_(Project.is_active.is_(True), Project.owner_id == current_user.id))
    if source_type in ("repository", "zip"):
        filters.append(Project.source_type == source_type)
    term = (search or "").strip()
    if term:
        escaped = term.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        pattern = f"%{escaped}%"
        filters.append(
            or_(
                Project.name.ilike(pattern, escape="\\"),
                Project.description.ilike(pattern, escape="\\"),
                Project.repository_url.ilike(pattern, escape="\\"),
            )
        )

    if response is not None:
        total = await db.scalar(select(func.count(Project.id)).where(*filters))
        response.headers["X-Total-Count"] = str(total)

    query = (
        select(Project)
        .options(selectinload(Project.owner))
        .where(*filters)
        .order_by(Project.created_at.desc(), Project.id.desc())
        .offset(skip)
        .limit(limit)
    )
    result = await db.execute(query)
    projects = result.scalars().all()
    member_roles = {}
    shared_ids = [p.id for p in projects if p.owner_id != current_user.id]
    if shared_ids and not is_system_admin(current_user):
        memberships = await db.execute(
            select(ProjectMember.project_id, ProjectMember.role).where(
                ProjectMember.project_id.in_(shared_ids), ProjectMember.user_id == current_user.id
            )
        )
        member_roles = dict(iter(memberships))
    return [
        _serialize_project(p, resolve_project_role(p, current_user, member_roles.get(p.id)))
        for p in projects
    ]


@router.get("/deleted", response_model=list[ProjectResponse])
async def read_deleted_projects(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    Retrieve deleted (soft-deleted) projects for current user.
    """
    query = select(Project).options(selectinload(Project.owner)).where(Project.is_active.is_(False))
    if not is_system_admin(current_user):
        query = query.where(Project.owner_id == current_user.id)
    projects = await db.scalars(query.order_by(Project.updated_at.desc()))
    return [_serialize_project(p, resolve_project_role(p, current_user)) for p in projects]


@router.get("/stats", response_model=StatsResponse)
async def get_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
    scope: Annotated[Literal["mine", "all"], Query()] = "all",
) -> Any:
    """Get statistics for accessible projects."""
    # System admins can have instance-wide scope. Aggregate in SQL without materializing
    # every issue, finding or task ID in the API process.
    visible = accessible_projects_filter(current_user, scope=scope)
    project_ids = select(Project.id).where(visible)
    total_projects, active_projects = (
        await db.execute(
            select(func.count(Project.id), func.count().filter(Project.is_active.is_(True))).where(
                visible
            )
        )
    ).one()

    audit_scope = AuditTask.project_id.in_(project_ids)
    agent_scope = AgentTask.project_id.in_(project_ids)
    tasks = union_all(
        select(AuditTask.status, AuditTask.quality_score).where(audit_scope),
        select(AgentTask.status, AgentTask.quality_score).where(agent_scope),
    ).subquery()
    completed = tasks.c.status == AgentTaskStatus.COMPLETED
    total_tasks, completed_tasks, avg_quality_score = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(completed),
                func.avg(tasks.c.quality_score).filter(completed, tasks.c.quality_score > 0),
            ).select_from(tasks)
        )
    ).one()

    issues = union_all(
        select((AuditIssue.status == "resolved").label("resolved"))
        .join(AuditTask, AuditIssue.task_id == AuditTask.id)
        .where(audit_scope),
        select(AgentFinding.status.in_(("fixed", "wont_fix", "false_positive")))
        .join(AgentTask, AgentFinding.task_id == AgentTask.id)
        .where(agent_scope),
    ).subquery()
    total_issues, resolved_issues = (
        await db.execute(
            select(func.count(), func.count().filter(issues.c.resolved)).select_from(issues)
        )
    ).one()

    return {
        "total_projects": total_projects,
        "active_projects": active_projects,
        "total_tasks": total_tasks,
        "completed_tasks": completed_tasks,
        "total_issues": total_issues,
        "resolved_issues": resolved_issues,
        "avg_quality_score": avg_quality_score or 0.0,
    }


@router.get("/{id}", response_model=ProjectResponse)
async def read_project(
    id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    Get project by ID.
    """
    project, role = await require_project_permission(
        db, id, current_user, ProjectPermission.VIEW, load_owner=True, detail="Vous n'êtes pas autorisé à voir ce projet"
    )

    return _serialize_project(project, role)


@router.put("/{id}", response_model=ProjectResponse)
async def update_project(
    id: str,
    *,
    db: AsyncSession = Depends(get_db),
    project_in: ProjectUpdate,
    current_user: User = Depends(deps.get_current_user),
    background_tasks: BackgroundTasks = None,
) -> Any:
    """
    Update project.
    """
    import json

    project, role = await require_project_permission(
        db,
        id,
        current_user,
        ProjectPermission.EDIT_PROJECT,
        load_owner=True,
        detail="Vous n'êtes pas autorisé à modifier ce projet",
    )

    update_data = project_in.model_dump(exclude_unset=True)
    if {"source_type", "repository_type", "repository_url"} & update_data.keys():
        url = update_data.get("repository_url", project.repository_url)
        source_type = update_data.get("source_type", project.source_type)
        if source_type == "zip":
            update_data["repository_url"] = None
        elif url is not None:
            await _require_git_url(url, update_data.get("repository_type", project.repository_type))
    if update_data.get("languages_manual") is None:
        update_data.pop("languages_manual", None)
    if update_data.get("languages_manual") is False:
        # Retour à l'automatique : le dernier bilan reprend sa place.
        report = json.loads(project.language_report or "{}")
        update_data["programming_languages"] = report.get("names", [])
    if "programming_languages" in update_data and update_data["programming_languages"] is not None:
        update_data["programming_languages"] = json.dumps(
            update_data["programming_languages"], ensure_ascii=False
        )

    source_changed = any(
        field in update_data and update_data[field] != getattr(project, field)
        for field in ("repository_url", "repository_type", "default_branch")
    )
    for field, value in update_data.items():
        setattr(project, field, value)

    project.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(project)
    if background_tasks is not None and source_changed and project.repository_url:
        background_tasks.add_task(_detect_project_languages, project.id, current_user.id)
    return _serialize_project(project, role)


@router.delete("/{id}")
async def delete_project(
    id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    Soft delete project.
    """
    project, _ = await require_project_permission(
        db, id, current_user, ProjectPermission.DELETE_PROJECT, detail="Vous n'êtes pas autorisé à supprimer ce projet"
    )

    project.is_active = False
    project.updated_at = datetime.now(UTC)
    await db.commit()
    return {"message": "Projet supprimé"}


@router.post("/{id}/restore")
async def restore_project(
    id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    Restore soft-deleted project.
    """
    project, _ = await require_project_permission(
        db, id, current_user, ProjectPermission.DELETE_PROJECT, detail="Vous n'êtes pas autorisé à restaurer ce projet"
    )

    project.is_active = True
    project.updated_at = datetime.now(UTC)
    await db.commit()
    return {"message": "Projet restauré"}


@router.delete("/{id}/permanent")
async def permanently_delete_project(
    id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    Permanently delete project.
    """
    project, _ = await require_project_permission(
        db, id, current_user, ProjectPermission.DELETE_PROJECT, detail="Vous n'êtes pas autorisé à supprimer définitivement ce projet"
    )

    # 如果是ZIP类型项目，删除关联的ZIP文件和元数据
    if project.source_type == "zip":
        try:
            await delete_project_zip(id)
            print(f"[Project] Fichier ZIP supprimé pour le projet {id}")
        except Exception as e:
            print(f"[Warning] Échec de la suppression du fichier ZIP : {e}")

    await db.delete(project)
    await db.commit()
    return {"message": "Projet supprimé définitivement"}


async def _detect_project_languages(project_id: str, user_id: str) -> None:
    """Tâche de fond : télécharge une copie du dépôt, lit chaque fichier, puis l'efface."""
    workspace_id = f"langages-{uuid.uuid4()}"
    try:
        async with AsyncSessionLocal() as db:
            project = await db.get(Project, project_id)
            user = await db.get(User, user_id)
            if project is None or user is None:
                return
            # Les droits ont pu être retirés depuis la mise en file.
            allowed, _ = await user_has_project_permission_by_id(
                db, project, user_id, ProjectPermission.SCAN
            )
            if not allowed:
                return
            saved = await db.scalar(select(UserConfig.other_config).where(UserConfig.user_id == user_id))
            config = decrypt_config(json.loads(saved), SENSITIVE_OTHER_FIELDS) if saved else {}
            tokens = {
                f"{kind}_token": repository_token(kind, config, is_superuser=is_system_admin(user))
                for kind in ("github", "gitlab", "gitea", "bitbucket", "gitblit")
            }
            ssh_key = config.get("sshPrivateKey")
            # La connexion est rendue avant le téléchargement, qui peut être long.
            db.expunge(project)
        async with _language_slots:
            # L'empreinte impose un clone Git, comme pour un audit par agents : l'archive ZIP
            # de certains dépôts sains dépasse les limites prévues contre les archives piégées.
            root, _ = await load_project_workspace(
                project,
                workspace_id,
                with_fingerprint=True,
                ssh_private_key=decrypt_sensitive_data(ssh_key) if ssh_key else None,
                **tokens,
            )
            report = await asyncio.to_thread(analyze_folder, root)
        async with AsyncSessionLocal() as db:
            await save_project_languages(db, project_id, report)
            await db.commit()
    except Exception as exc:
        logger.warning("Langages du projet %s non détectés : %s", project_id, type(exc).__name__)
    finally:
        await asyncio.to_thread(cleanup_workspace, workspace_id)


async def _scan_then_detect_languages(
    project_id: str, user_id: str, task_id: str, user_config: dict
) -> None:
    await scan_repo_task(task_id, AsyncSessionLocal, user_config)
    await _detect_project_languages(project_id, user_id)


@router.get("/{id}/files")
async def get_project_files(
    id: str,
    branch: str | None = None,
    exclude_patterns: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    Get list of files in the project.
    可选参数:
    - branch: 指定仓库分支（仅对仓库类型项目有效）
    - exclude_patterns: JSON 格式的排除模式数组，如 ["node_modules/**", "*.log"]
    """
    project, _ = await require_project_permission(
        db, id, current_user, ProjectPermission.VIEW, detail="Vous n'êtes pas autorisé à voir ce projet"
    )

    # 解析排除模式
    parsed_exclude_patterns = []
    if exclude_patterns:
        try:
            parsed_exclude_patterns = json.loads(exclude_patterns)
        except json.JSONDecodeError:
            pass

    files = []

    if project.source_type == "zip":
        # Handle ZIP project
        try:
            async with open_project_zip(id, project.owner_id) as archive:
                with zipfile.ZipFile(archive) as zip_ref:
                    for file_info in zip_ref.infolist():
                        name = file_info.filename
                        if (
                            not file_info.is_dir()
                            and not should_exclude(name, parsed_exclude_patterns)
                            and is_text_file(name)
                        ):
                            files.append({"path": name, "size": file_info.file_size})
        except FileNotFoundError:
            return []
        except Exception as e:
            print(f"Error reading zip file: {e}")
            raise HTTPException(status_code=500, detail="Impossible de lire les fichiers du projet") from None

    elif project.source_type == "repository":
        # Handle Repository project
        if not project.repository_url:
            return []
        await _require_git_url(project.repository_url, project.repository_type)

        # Get tokens from user config
        from sqlalchemy.future import select

        result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
        config = result.scalar_one_or_none()

        other_config = {}
        ssh_private_key = None

        if config and config.other_config:
            other_config = decrypt_config(json.loads(config.other_config), SENSITIVE_OTHER_FIELDS)
            if other_config.get("sshPrivateKey"):
                ssh_private_key = decrypt_sensitive_data(other_config["sshPrivateKey"])

        # 检查是否为SSH URL
        is_ssh_url = GitSSHOperations.is_ssh_url(project.repository_url)
        repo_type = project.repository_type or "other"
        target_branch = branch or project.default_branch or "main"

        try:
            if is_ssh_url:
                # 使用SSH方式获取文件列表
                if not ssh_private_key:
                    raise HTTPException(
                        status_code=400,
                        detail="Le dépôt utilise une URL SSH, mais aucune clé SSH n'est configurée. Générez d'abord une clé SSH dans les paramètres.",
                    )

                print(f"🔐 Récupération de la liste des fichiers via SSH : {project.repository_url}")
                files_with_content = await prepare_in_thread(
                    GitSSHOperations.get_repo_files_via_ssh,
                    project.repository_url,
                    ssh_private_key,
                    target_branch,
                    parsed_exclude_patterns,
                    max_file_size=settings.MAX_FILE_SIZE_BYTES if repo_type == "gitblit" else None,
                )
                files = [
                    {
                        "path": f["path"],
                        "size": f["size"] if repo_type == "gitblit" else len(f["content"]),
                    }
                    for f in files_with_content
                ]
            else:
                # 使用API方式获取文件列表
                token = repository_token(
                    repo_type, other_config, is_superuser=is_system_admin(current_user)
                )

                if repo_type == "github":
                    # 传入用户自定义排除模式
                    repo_files = await get_github_files(
                        project.repository_url, target_branch, token, parsed_exclude_patterns
                    )
                elif repo_type == "gitlab":
                    # 传入用户自定义排除模式
                    repo_files = await get_gitlab_files(
                        project.repository_url, target_branch, token, parsed_exclude_patterns
                    )
                elif repo_type == "gitea":
                    repo_files = await get_gitea_files(
                        project.repository_url, target_branch, token, parsed_exclude_patterns
                    )
                elif repo_type == "bitbucket":
                    repo_files = await get_bitbucket_files(
                        project.repository_url, target_branch, token, parsed_exclude_patterns
                    )
                elif repo_type == "gitblit":
                    repo_files = await get_gitblit_files(
                        project.repository_url, target_branch, token, parsed_exclude_patterns
                    )
                else:
                    raise HTTPException(status_code=400, detail="Type de dépôt non pris en charge")
                files = [
                    {"path": f["path"], "size": f["size"] if repo_type == "gitblit" else 0}
                    for f in repo_files
                ]
        except HTTPException:
            raise
        except Exception as e:
            print(f"Error fetching repo files: {e}")
            raise HTTPException(status_code=500, detail=f"Impossible d'obtenir les fichiers du dépôt : {str(e)}") from e

    return files


class ScanRequest(BaseModel):
    file_paths: list[str] | None = None
    full_scan: bool = True
    exclude_patterns: list[str] | None = None
    branch_name: str | None = None
    rule_set_id: str | None = None
    prompt_template_id: str | None = None


@router.post("/{id}/scan")
async def scan_project(
    id: str,
    background_tasks: BackgroundTasks,
    scan_request: ScanRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    Start a scan task.
    """
    project, _ = await require_project_permission(
        db, id, current_user, ProjectPermission.SCAN, detail="Vous n'êtes pas autorisé à analyser ce projet"
    )

    if project.source_type == "repository":
        await _require_git_url(project.repository_url, project.repository_type)

    # 获取分支和排除模式
    branch_name = scan_request.branch_name if scan_request else None
    exclude_patterns = scan_request.exclude_patterns if scan_request else None

    await quotas.consume(db, current_user, quotas.AUDIT)
    # Create Task Record
    task = AuditTask(
        project_id=project.id,
        created_by=current_user.id,
        task_type="repository",
        status="pending",
        branch_name=branch_name or project.default_branch or "main",
        exclude_patterns=json.dumps(exclude_patterns or []),
        scan_config=json.dumps(scan_request.dict()) if scan_request else "{}",
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)

    # 获取用户配置（包含解密敏感字段）
    result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
    config = result.scalar_one_or_none()
    user_config = {}
    if config:
        llm_config = json.loads(config.llm_config) if config.llm_config else {}
        other_config = json.loads(config.other_config) if config.other_config else {}
        # 解密敏感字段
        llm_config = decrypt_config(llm_config, SENSITIVE_LLM_FIELDS)
        other_config = decrypt_config(other_config, SENSITIVE_OTHER_FIELDS)
        user_config = {
            "llmConfig": llm_config,
            "otherConfig": other_config,
        }

    # 将扫描配置注入到 user_config 中，以便 scan_repo_task 使用
    if scan_request:
        user_config["scan_config"] = {
            "file_paths": scan_request.file_paths or [],
            "exclude_patterns": scan_request.exclude_patterns or [],
            "rule_set_id": scan_request.rule_set_id,
            "prompt_template_id": scan_request.prompt_template_id,
        }
    # Trigger Background Task
    background_tasks.add_task(
        _scan_then_detect_languages, project.id, current_user.id, task.id, user_config
    )

    return {"task_id": task.id, "status": "started"}


# ============ ZIP文件管理端点 ============


class ZipFileMetaResponse(BaseModel):
    has_file: bool
    original_filename: str | None = None
    file_size: int | None = None
    uploaded_at: str | None = None


@router.get("/{id}/zip", response_model=ZipFileMetaResponse)
async def get_project_zip_info(
    id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    获取项目ZIP文件信息
    """
    project, _ = await require_project_permission(
        db, id, current_user, ProjectPermission.VIEW, detail="Vous n'êtes pas autorisé à voir ce projet"
    )

    # 获取元数据
    meta = await get_project_zip_meta(id, owner_id=project.owner_id)
    if meta:
        return {
            "has_file": True,
            "original_filename": meta.get("original_filename"),
            "file_size": meta.get("file_size"),
            "uploaded_at": meta.get("uploaded_at"),
        }

    return {"has_file": False}


@router.post("/{id}/zip")
async def upload_project_zip(
    id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    上传或更新项目ZIP文件
    """
    if not is_valid_project_id(id):
        raise HTTPException(status_code=400, detail="ID de projet non valide")
    project, _ = await require_project_permission(
        db,
        id,
        current_user,
        ProjectPermission.MANAGE_SOURCE,
        for_update=True,
        detail="Vous n'êtes pas autorisé à gérer ce projet",
    )

    # 检查项目类型
    if project.source_type != "zip":
        raise HTTPException(status_code=400, detail="Seuls les projets de type ZIP acceptent l'envoi de fichiers ZIP")

    # 验证文件类型
    if not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Envoyez un fichier au format ZIP")

    # 保存到临时文件
    temp_file_id = str(uuid.uuid4())
    temp_file_path = f"/tmp/{temp_file_id}.zip"

    try:
        with open(temp_file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # 检查文件大小
        file_size = os.path.getsize(temp_file_path)
        if file_size > MAX_ARCHIVE_BYTES:
            raise HTTPException(status_code=400, detail="La taille du fichier ne peut pas dépasser 500 Mo")

        # Le suivi des corrections a besoin de la version auditée, que ce ZIP va remplacer.
        await keep_current_zip(db, project)
        # 保存到持久化存储
        meta = await save_project_zip(id, temp_file_path, file.filename, owner_id=project.owner_id)
        await db.commit()
        try:
            async with open_project_zip(id, project.owner_id) as archive:
                report = await asyncio.to_thread(analyze_archive, archive)
            await save_project_languages(db, id, report)
            await db.commit()
        except (OSError, RuntimeError, ValueError, zipfile.BadZipFile):
            # Archive illisible : l'audit le signalera, l'envoi reste enregistré.
            pass

        return {
            "message": "Fichier ZIP envoyé",
            "original_filename": meta["original_filename"],
            "file_size": meta["file_size"],
            "uploaded_at": meta["uploaded_at"],
        }
    finally:
        # 清理临时文件
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)


@router.delete("/{id}/zip")
async def delete_project_zip_file(
    id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    删除项目ZIP文件
    """
    project, _ = await require_project_permission(
        db, id, current_user, ProjectPermission.MANAGE_SOURCE, detail="Vous n'êtes pas autorisé à gérer ce projet"
    )

    deleted = await delete_project_zip(id)

    if deleted:
        return {"message": "Fichier ZIP supprimé"}
    else:
        return {"message": "Aucun fichier ZIP trouvé"}


# ============ 分支管理端点 ============


@router.get("/{id}/branches")
async def get_project_branches(
    id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    获取项目仓库的分支列表
    """
    project, _ = await require_project_permission(
        db, id, current_user, ProjectPermission.VIEW, detail="Vous n'êtes pas autorisé à voir ce projet"
    )

    # 检查是否为仓库类型项目
    if project.source_type != "repository":
        raise HTTPException(status_code=400, detail="Seuls les projets de type dépôt permettent de récupérer les branches")

    if not project.repository_url:
        raise HTTPException(status_code=400, detail="Aucune adresse de dépôt configurée pour le projet")
    await _require_git_url(project.repository_url, project.repository_type)

    # 获取用户配置的 Token
    config = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
    config = config.scalar_one_or_none()

    other_config = {}
    if config and config.other_config:
        other_config = decrypt_config(json.loads(config.other_config), SENSITIVE_OTHER_FIELDS)

    repo_type = project.repository_type or "other"
    token = repository_token(repo_type, other_config, is_superuser=is_system_admin(current_user))

    # 详细日志
    print(f"[Branch] Projet : {project.name}, type : {repo_type}")

    try:
        if repo_type == "github":
            if not token:
                print("[Branch] Avertissement : jeton GitHub non configuré, l'API peut limiter les requêtes")
            branches = await get_github_branches(project.repository_url, token)
        elif repo_type == "gitlab":
            if not token:
                print("[Branch] Avertissement : jeton GitLab non configuré, les dépôts privés peuvent être inaccessibles")
            branches = await get_gitlab_branches(project.repository_url, token)
        elif repo_type == "gitea":
            if not token:
                print("[Branch] Avertissement : jeton Gitea non configuré, les dépôts privés peuvent être inaccessibles")
            branches = await get_gitea_branches(project.repository_url, token)
        elif repo_type == "bitbucket":
            branches = await get_bitbucket_branches(project.repository_url, token)
        elif repo_type == "gitblit":
            if GitSSHOperations.is_ssh_url(project.repository_url):
                key = decrypt_sensitive_data(other_config.get("sshPrivateKey", ""))
                branches = await get_gitblit_branches(project.repository_url, ssh_private_key=key)
            else:
                branches = await get_gitblit_branches(project.repository_url, token)
        else:
            # 对于其他类型，返回默认分支
            print(f"[Branch] Le type de dépôt '{repo_type}' ne permet pas de récupérer les branches, branche par défaut renvoyée")
            branches = [project.default_branch or "main"]

        print(f"[Branch] Branches récupérées : {len(branches)}")

        # 将默认分支放在第一位
        default_branch = project.default_branch or "main"
        if default_branch in branches:
            branches.remove(default_branch)
            branches.insert(0, default_branch)

        return {"branches": branches, "default_branch": default_branch}

    except Exception as e:
        error_msg = str(e)
        print(f"[Branch] Échec de la récupération des branches : {error_msg}")
        # 返回默认分支作为后备
        return {
            "branches": [project.default_branch or "main"],
            "default_branch": project.default_branch or "main",
            "error": str(e),
        }
