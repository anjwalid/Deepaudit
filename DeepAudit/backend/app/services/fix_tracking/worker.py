"""Exécution d'un suivi : préparer la comparaison, vérifier les corrections, auditer les nouveautés."""

import asyncio
import logging
import shutil
import tempfile
from collections.abc import Callable, Iterable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from docker.errors import DockerException
from sqlalchemy import func, null, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.encryption import decrypt_sensitive_data
from app.models.agent_task import (
    AgentFinding,
    AgentTask,
    AgentTaskPhase,
    AgentTaskStatus,
    CriticVerdict,
    FindingStatus,
)
from app.models.fix_review import (
    CodeManifest,
    FixReview,
    FixReviewItem,
    FixReviewStatus,
    FixVerdict,
)
from app.models.project import Project
from app.models.work_queue import QueueTicket
from app.services import load, shared_model
from app.services.audit_engine import persistence
from app.services.audit_engine.agents.budget import AuditGateway, AuditTokenBudget
from app.services.audit_engine.agents.orchestrator import _build_index
from app.services.audit_engine.blackboard import AuditBlackboard
from app.services.audit_engine.intelligence import CodeIndex, CodeIntelligenceService, LSPBridge
from app.services.audit_engine.runtime.gateway import is_recoverable_error
from app.services.audit_engine.sandbox import PersistentSandbox, SandboxImageRouter, SandboxSpec
from app.services.audit_engine.workspace_loader import cleanup_workspace, load_project_workspace
from app.services.git_ssh_service import GitSSHOperations
from app.services.llm import LLMService
from app.services.llm.factory import LLMFactory
from app.services.llm.types import FatalLLMError
from app.services.zip_storage import get_project_zip_meta, open_project_zip
from app.utils.async_utils import prepare_in_thread
from app.utils.repo_utils import repository_token

from .compare import compare, focus_files
from .manifest import build_manifest, load_manifest, save_manifest
from .verifier import HIGH, Outcome, Workspace, clean_output, group_items, verify_group

logger = logging.getLogger(__name__)

RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
CONCURRENCY = 4
_WATCH_SECONDS = 1.0
_IGNORED = {FindingStatus.FALSE_POSITIVE, FindingStatus.DUPLICATE, "rejected_fp"}


class ReviewError(ValueError):
    """Un problème que l'utilisateur peut comprendre et corriger."""


class _NoSandbox(Exception):
    """La personne a choisi de ne pas utiliser de conteneur."""


class _Stopped(asyncio.CancelledError):
    """Le suivi a été arrêté ou repris ailleurs."""


def kept_findings(findings: Iterable[AgentFinding]) -> list[AgentFinding]:
    """Les failles à suivre : pas les faux positifs ni les doublons."""
    kept = [f for f in findings if f.critic_verdict != CriticVerdict.REJECTED_FP and f.status not in _IGNORED]
    return sorted(kept, key=lambda f: (RANK.get(str(f.severity).lower(), 5), f.file_path or "", f.line_start or 0))


def snapshot_of(finding: AgentFinding) -> dict:
    chain = [
        {key: step.get(key) for key in ("role", "file_path", "line_start", "code_snippet", "explanation") if step.get(key)}
        for step in finding.evidence_chain or [] if isinstance(step, dict)
    ]
    sink = next((step for step in reversed(chain) if step.get("role") == "sink"), chain[-1] if chain else {})
    return {
        "title": finding.title, "severity": str(finding.severity or "medium").lower(),
        "vulnerability_type": finding.vulnerability_type, "cwe_id": finding.cwe_id,
        "file": finding.file_path, "line": finding.line_start, "function": finding.function_name,
        "code": sink.get("code_snippet") or finding.code_snippet,
        "code_line": sink.get("line_start") or finding.line_start,
        "description": finding.description, "impact": finding.xai_impact,
        "source": finding.source, "sink": finding.sink, "chain": chain[:12],
        "preconditions": finding.attack_preconditions, "suggestion": finding.suggestion,
        "poc_code": finding.poc_code, "poc_steps": finding.poc_steps,
    }


# --- Garder la version de départ -------------------------------------------------------------------


async def _zip_manifest(archive, *, outline: bool) -> dict:
    """Empreintes d'un ZIP, comme l'audit l'a vu (sans le dossier unique qui entoure tout)."""
    from app.services.audit_engine.workspace_loader import _extract_workspace

    folder = tempfile.mkdtemp(prefix="deepaudit-base-")
    try:
        await prepare_in_thread(_extract_workspace, archive, folder, False)
        root = Path(folder)
        real = [entry for entry in root.iterdir() if entry.name not in {"__MACOSX", ".DS_Store"}]
        if len(real) == 1 and real[0].is_dir() and not real[0].is_symlink():
            root = real[0]
        return await asyncio.to_thread(build_manifest, root, outline=outline)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _digest(archive) -> str:
    from hashlib import sha256

    digest = sha256()
    archive.seek(0)
    while chunk := archive.read(1024 * 1024):
        digest.update(chunk)
    archive.seek(0)
    return digest.hexdigest()


async def _tasks_without_manifest(db: AsyncSession, project_id: str) -> list[AgentTask]:
    return list(
        await db.scalars(
            select(AgentTask)
            .outerjoin(CodeManifest, CodeManifest.owner_id == AgentTask.id)
            .where(AgentTask.project_id == project_id, CodeManifest.owner_id.is_(None), AgentTask.audit_plan.is_not(None))
        )
    )


async def keep_current_zip(db: AsyncSession, project: Project) -> None:
    """Avant de remplacer le ZIP, garder les empreintes de la version déjà auditée.

    Sert aux audits faits avant l'arrivée du suivi. Un échec n'empêche jamais l'envoi.
    L'appelant valide la transaction, après avoir remplacé le fichier.
    """
    try:
        waiting = [t for t in await _tasks_without_manifest(db, project.id) if t.audit_plan.get("source_fingerprint")]
        if not waiting:
            return
        async with open_project_zip(project.id, project.owner_id) as archive:
            digest = await asyncio.to_thread(_digest, archive)
            same = [task for task in waiting if task.audit_plan["source_fingerprint"] == digest]
            if not same:
                return
            manifest = await _zip_manifest(archive, outline=True)
        async with db.begin_nested():
            for task in same:
                await save_manifest(db, task.id, project.id, manifest, digest)
    except FileNotFoundError:
        return
    except Exception as exc:
        logger.warning("Ancienne version non gardée pour le projet %s : %s", project.id, exc)


async def save_base_zip(db: AsyncSession, task: AgentTask, path: str) -> bool:
    """Le ZIP de la v1 redonné à la main. Vrai si c'est exactement celui de l'audit."""
    with open(path, "rb") as archive:
        digest = await asyncio.to_thread(_digest, archive)
        manifest = await _zip_manifest(archive, outline=True)
    if not manifest["files"]:
        raise ReviewError("Ce ZIP ne contient aucun fichier de code")
    await save_manifest(db, task.id, task.project_id, manifest, digest)
    await db.commit()
    return digest == (task.audit_plan or {}).get("source_fingerprint")


# --- Exécution --------------------------------------------------------------------------------------


async def _claim(session_factory, review_id: str, statuses: tuple[str, ...], status: str, run_id: str) -> FixReview | None:
    values = {
        "status": status, "run_id": run_id, "owner": persistence.worker_identity(),
        "error_message": None, "completed_at": None,
    }
    if status == FixReviewStatus.RUNNING:
        values["started_at"] = func.coalesce(FixReview.started_at, datetime.now(UTC))
    async with session_factory() as db:
        done = await db.execute(
            update(FixReview).where(FixReview.id == review_id, FixReview.status.in_(statuses)).values(**values)
        )
        await db.commit()
        return await db.get(FixReview, review_id, populate_existing=True) if done.rowcount else None


async def _update(session_factory, review_id: str, run_id: str, **values) -> None:
    async with session_factory() as db:
        done = await db.execute(
            update(FixReview).where(FixReview.id == review_id, FixReview.run_id == run_id).values(**values)
        )
        await db.commit()
        if not done.rowcount:
            raise _Stopped


async def _loader_options(session_factory, project_id: str, user_id: str) -> tuple[Project, dict]:
    """Le projet et les accès Git de la personne. Aucun modèle d'IA n'est nécessaire pour lire le code."""
    async with session_factory() as db:
        project, is_admin = await persistence._authorized_worker_project(db, project_id, user_id)
        other = await shared_model.personal_settings(db, user_id)
    options = {
        f"{name}_token": repository_token(name, other, is_superuser=is_admin)
        for name in ("github", "gitlab", "gitea", "bitbucket", "gitblit")
    }
    if project.repository_type == "gitblit" and GitSSHOperations.is_ssh_url(project.repository_url or ""):
        options["ssh_private_key"] = decrypt_sensitive_data(other.get("sshPrivateKey", ""))
    return project, options


def _describe(exc: BaseException) -> str:
    return str(exc).strip() or type(exc).__name__


async def _base_manifest(session_factory, review: FixReview, project: Project, options: dict) -> dict | None:
    async with session_factory() as db:
        manifest = await load_manifest(db, review.base_review_id or review.base_task_id)
        task = await db.get(AgentTask, review.base_task_id) if review.base_task_id else None
    if manifest is not None or review.base_review_id or task is None or project.source_type == "zip":
        return manifest
    commit = (task.audit_plan or {}).get("source_fingerprint")
    if not commit:
        return None
    workspace = f"base-{review.id}"
    try:
        root = await load_project_workspace(project, workspace, workspace_id=workspace, commit=commit, **options)
        manifest = await asyncio.to_thread(build_manifest, root)
    except Exception as exc:
        logger.info("Version de départ non relue pour le suivi %s : %s", review.id, exc)
        return None
    finally:
        await asyncio.to_thread(cleanup_workspace, workspace)
    async with session_factory() as db:
        await save_manifest(db, task.id, project.id, manifest, commit)
        await db.commit()
    return manifest


async def prepare_review(review_id: str, session_factory: Callable) -> None:
    """Comparer les deux versions, sans IA, pour montrer ce qui sera vérifié avant de lancer."""
    run_id = str(uuid4())
    review = await _claim(session_factory, review_id, (FixReviewStatus.PREPARING,), FixReviewStatus.PREPARING, run_id)
    if review is None:
        return
    workspace = f"fix-{run_id}"
    try:
        project, options = await _loader_options(session_factory, review.project_id, review.created_by)
        root, fingerprint = await load_project_workspace(
            project, workspace, workspace_id=workspace, branch_name=review.branch_name, with_fingerprint=True, **options
        )
        base = await _base_manifest(session_factory, review, project, options)
        manifest = await asyncio.to_thread(build_manifest, root, previous=base)
        if base is None and review.base_task_id and not review.base_review_id:
            async with session_factory() as db:
                task = await db.get(AgentTask, review.base_task_id)
                if task is not None and (task.audit_plan or {}).get("source_fingerprint") == fingerprint:
                    # Le projet contient encore exactement la version auditée.
                    base = manifest
                    await save_manifest(db, task.id, project.id, manifest, fingerprint)
                    await db.commit()
        if not manifest["files"]:
            raise ReviewError("La nouvelle version ne contient aucun fichier")
        label = fingerprint[:12]
        if project.source_type == "zip":
            label = ((await get_project_zip_meta(project.id, project.owner_id)) or {}).get("original_filename") or label
        async with session_factory() as db:
            await save_manifest(db, review_id, project.id, manifest, fingerprint)
            await db.commit()
        await _update(
            session_factory, review_id, run_id, status=FixReviewStatus.READY, changes=compare(base, manifest),
            source_fingerprint=fingerprint, source_label=label[:500],
        )
    except _Stopped:
        return
    except Exception as exc:
        logger.warning("Préparation du suivi %s impossible : %s", review_id, exc)
        try:
            await _update(
                session_factory, review_id, run_id, status=FixReviewStatus.FAILED,
                error_message=_describe(exc), completed_at=datetime.now(UTC),
            )
        except _Stopped:
            pass
    finally:
        await asyncio.to_thread(cleanup_workspace, workspace)


@asynccontextmanager
async def _open_workspace(review: FixReview, root: str, bundle: dict, llm: LLMService, cancel: asyncio.Event, warn):
    spent = review.tokens_used or 0
    budget = AuditTokenBudget(max(1, review.token_budget - spent) if review.token_budget else None)
    timeouts = llm.get_agent_timeout_config()
    language = bundle["otherConfig"].get("outputLanguage") or settings.OUTPUT_LANGUAGE
    with tempfile.TemporaryDirectory(prefix="deepaudit-fix-") as temp:
        async with AsyncExitStack() as stack:
            database = Path(temp) / "index.sqlite"
            repo = await prepare_in_thread(_build_index, Path(root).resolve(), database, exclude_patterns=[], target_files=None)
            index = stack.enter_context(CodeIndex(root, database))
            languages = sorted(repo.languages, key=lambda name: (-repo.languages[name], name))
            sandbox = None
            try:
                if review.sandbox_scope == "off":
                    raise _NoSandbox
                chosen = await asyncio.to_thread(SandboxImageRouter().route, languages)
                sandbox = PersistentSandbox(SandboxSpec(
                    task_id=review.id, profile=chosen.profile, image=chosen.image, labels={"deepaudit.run_id": review.run_id},
                ))
                stack.push_async_callback(sandbox.close)
                await sandbox.start(Path(root))
            except _NoSandbox:
                pass
            except (DockerException, OSError, RuntimeError) as exc:
                sandbox = None
                logger.warning("Suivi %s sans sandbox : %s", review.id, exc)
                await warn("sandbox_unavailable")
            lsp = LSPBridge(sandbox, primary_languages=languages if sandbox else [])
            stack.push_async_callback(lsp.close)
            yield Workspace(
                review_id=review.id, root=index.repo_root, index=index,
                intelligence=CodeIntelligenceService(index, sandbox, lsp=lsp),
                board=AuditBlackboard(review.id, Path(temp)), gateway=AuditGateway(llm, budget), sandbox=sandbox,
                language=language, tool_timeout=timeouts["tool_timeout"], agent_timeout=timeouts["sub_agent_timeout"],
                cancel=cancel, changes=review.changes or {},
            )


async def _save_items(session_factory, review_id, run_id, keys, results: dict[str, Outcome], error, tokens: int) -> None:
    async with session_factory() as db:
        if not await db.scalar(select(FixReview.id).where(FixReview.id == review_id, FixReview.run_id == run_id)):
            raise _Stopped
        for item in await db.scalars(select(FixReviewItem).where(FixReviewItem.id.in_(keys))):
            result = results.get(item.id)
            item.tokens_used = (item.tokens_used or 0) + tokens // len(keys)
            if result is None:
                item.status, item.error_message = "failed", error or "l'IA n'a pas rendu son résultat"
                continue
            item.status, item.error_message = "done", None
            item.verdict, item.method, item.reasoning = result.verdict, result.method, result.reasoning
            item.evidence, item.remaining, item.notes = result.evidence, result.remaining, result.notes
            item.test_output = clean_output(result.test_output)
            item.regression = item.previous_verdict == FixVerdict.FIXED and result.verdict == FixVerdict.STILL_PRESENT
        await db.commit()


async def _check_fixes(space: Workspace, session_factory, review: FixReview, run_id: str, only: str | None) -> None:
    async with session_factory() as db:
        rows = await db.scalars(
            select(FixReviewItem).where(
                FixReviewItem.review_id == review.id,
                FixReviewItem.id == only if only else FixReviewItem.status.in_(("pending", "running", "failed")),
            ).order_by(FixReviewItem.position)
        )
        waiting = [(item.id, item.snapshot) for item in rows]

    def tested(snapshot: dict) -> bool:
        return review.sandbox_scope == "all" or (
            review.sandbox_scope == "high" and str(snapshot.get("severity")).lower() in HIGH
        )

    # Un essai dans la sandbox prouve une seule faille : ces agents-là ne sont pas partagés.
    alone = [{key: snapshot} for key, snapshot in waiting if tested(snapshot)]
    groups = iter([*alone, *group_items([(key, snapshot) for key, snapshot in waiting if not tested(snapshot)])])
    fatal: list[BaseException] = []

    async def work():
        for group in groups:
            if space.cancel.is_set() or fatal:
                return
            keys = list(group)
            dynamic = all(tested(snapshot) for snapshot in group.values())
            async with session_factory() as db:
                await db.execute(update(FixReviewItem).where(FixReviewItem.id.in_(keys)).values(status="running", error_message=None))
                await db.commit()
            results, error = {}, None
            suffix = keys[0][:8]
            try:
                results, error = await verify_group(space, group, dynamic=dynamic)
            except FatalLLMError as exc:
                fatal.append(exc)
                error = _describe(exc)
            except asyncio.CancelledError:
                async with session_factory() as db:
                    await db.execute(update(FixReviewItem).where(FixReviewItem.id.in_(keys)).values(status="pending"))
                    await db.commit()
                raise
            except Exception as exc:
                logger.exception("Vérification impossible pour %s", keys)
                error = _describe(exc)
            spent = sum(
                space.gateway.budget.usage_for(name).total_tokens
                for name in (f"fix-{suffix}-1", f"fix-{suffix}-2", *(f"check-{key[:8]}" for key in keys))
            )
            await _save_items(session_factory, review.id, run_id, keys, results, error, spent)
            await _update(
                session_factory, review.id, run_id,
                tokens_used=(review.tokens_used or 0) + space.gateway.budget.usage.total_tokens,
            )

    async with session_factory() as db:
        agents = min(CONCURRENCY, (await load.read(db)).agents_per_audit)
    async with asyncio.TaskGroup() as group:
        for _ in range(min(agents, max(1, len(waiting)))):
            group.create_task(work())
    if fatal:
        raise fatal[0]


def _same_flaw(finding: AgentFinding, snapshot: dict, moved: dict[str, str]) -> bool:
    """La faille trouvée par l'audit des nouveautés est-elle une ancienne faille ?"""
    old_file = moved.get(snapshot.get("file"), snapshot.get("file"))
    if not finding.file_path or finding.file_path != old_file:
        return False
    same_kind = finding.vulnerability_type == snapshot.get("vulnerability_type") or (
        finding.cwe_id and finding.cwe_id == snapshot.get("cwe_id")
    )
    if not same_kind:
        return False
    if finding.function_name and snapshot.get("function"):
        return finding.function_name.split(".")[-1] == snapshot["function"].split(".")[-1]
    return abs((finding.line_start or 0) - (snapshot.get("line") or 0)) <= 15


async def _audit_changes(session_factory, review: FixReview, run_id: str, project: Project, cancel, warn) -> None:
    """Les agents habituels auditent le code changé et ses voisins directs, dans une tâche normale du projet."""
    changes = review.changes or {}
    focus = focus_files(changes)
    if not focus:
        return
    async with session_factory() as db:
        task = await db.get(AgentTask, review.audit_task_id) if review.audit_task_id else None
        if task is None:
            left = max(1, review.token_budget - (review.tokens_used or 0)) if review.token_budget else None
            task = AgentTask(
                id=str(uuid4()), project_id=project.id, name=f"Nouveautés de la v{review.number} de {project.name}"[:255],
                status=AgentTaskStatus.PENDING, current_phase=AgentTaskPhase.BASELINE, engine_version="v2",
                engine_mode="standard", audit_profile="standard", max_concurrency=CONCURRENCY,
                audit_scope={
                    "fix_review_id": review.id, "focus_files": focus,
                    "follow_up": {
                        key: changes.get(key)
                        for key in ("routes_added", "routes_removed", "functions", "added", "deleted")
                    },
                },
                verification_level={"none": "analysis_only", "off": "no_sandbox"}.get(review.sandbox_scope, "sandbox"),
                branch_name=review.branch_name, created_by=review.created_by,
                # NULL explicite : sinon les anciens plafonds par défaut de la table s'appliquent.
                token_budget=left or null(), timeout_seconds=null(), security_score=None,
            )
            db.add(task)
            await db.flush()
            await db.execute(update(FixReview).where(FixReview.id == review.id, FixReview.run_id == run_id).values(audit_task_id=task.id))
            await db.commit()
        task_id, resume = task.id, task.status != AgentTaskStatus.PENDING
        # Un audit terminé avec un message a laissé des morceaux de côté : reprendre les refait.
        finished = task.status == AgentTaskStatus.COMPLETED and not task.error_message
        before = task.tokens_used or 0
    if not finished:
        runner = asyncio.create_task(persistence.run_v2_task_worker(task_id, session_factory, resume=resume))
        stop = asyncio.create_task(cancel.wait())
        try:
            await asyncio.wait((runner, stop), return_when=asyncio.FIRST_COMPLETED)
            if cancel.is_set():
                persistence.request_task_cancel(task_id)
            await asyncio.gather(runner, return_exceptions=True)
        finally:
            stop.cancel()
            if not runner.done():
                persistence.request_task_cancel(task_id)
                await asyncio.gather(runner, return_exceptions=True)
        if cancel.is_set():
            raise _Stopped
    async with session_factory() as db:
        task = await db.get(AgentTask, task_id, populate_existing=True)
        findings = kept_findings(await db.scalars(select(AgentFinding).where(AgentFinding.task_id == task_id)))
        items = list(await db.scalars(select(FixReviewItem).where(FixReviewItem.review_id == review.id)))
        moved, known = dict(changes.get("moved") or ()), {}
        for finding in findings:
            old = next((item for item in items if _same_flaw(finding, item.snapshot, moved)), None)
            if old is None:
                continue
            known[finding.id] = old.id
            if old.verdict == FixVerdict.FIXED:
                # Deux agents se contredisent sur la même faille : c'est à l'humain de trancher.
                old.verdict = FixVerdict.NEEDS_REVIEW
                old.notes = [*(old.notes or []), "found_again"]
        status, error = task.status, task.error_message
        fingerprint = (task.audit_plan or {}).get("source_fingerprint")
        await db.execute(
            update(FixReview).where(FixReview.id == review.id, FixReview.run_id == run_id).values(
                known_findings=known, tokens_used=FixReview.tokens_used + max(0, (task.tokens_used or 0) - before),
            )
        )
        await db.commit()
    if fingerprint and fingerprint != review.source_fingerprint:
        await warn("source_changed_during_audit")
    if status != AgentTaskStatus.COMPLETED:
        raise ReviewError(f"L'audit des nouveautés s'est arrêté : {error or 'cause inconnue'}")
    if error:
        await warn("new_code_incomplete")


async def run_review(review_id: str, session_factory: Callable, *, only_item: str | None = None) -> None:
    """Vérifier les corrections puis auditer les nouveautés. Ce qui est déjà fait n'est jamais refait."""
    run_id = str(uuid4())
    review = await _claim(
        session_factory, review_id, (FixReviewStatus.RUNNING,), FixReviewStatus.RUNNING, run_id
    )
    if review is None:
        return
    workspace, cancel = f"fix-{run_id}", asyncio.Event()
    adapter = None
    # Ces avertissements seront redonnés si le problème existe encore.
    outdated = {"sandbox_unavailable"} | (set() if only_item else {"new_code_incomplete"})
    warnings = [w for w in review.warnings or [] if w not in outdated]

    async def warn(code: str) -> None:
        if code not in warnings:
            warnings.append(code)
            await _update(session_factory, review_id, run_id, warnings=list(warnings))

    async def watch() -> None:
        while not cancel.is_set():
            await asyncio.sleep(_WATCH_SECONDS)
            async with session_factory() as db:
                active = await db.scalar(
                    select(FixReview.id).where(
                        FixReview.id == review_id, FixReview.run_id == run_id, FixReview.status == FixReviewStatus.RUNNING
                    )
                )
            if not active:
                cancel.set()

    watcher = asyncio.create_task(watch())
    try:
        if warnings != (review.warnings or []):
            await _update(session_factory, review_id, run_id, warnings=list(warnings))
        project, options = await _loader_options(session_factory, review.project_id, review.created_by)
        async with session_factory() as db:
            bundle = await shared_model.user_bundle(db, review.created_by)
        await _update(
            session_factory, review_id, run_id,
            model_name=shared_model.with_model(review.model_name, shared_model.display_name(bundle["llmConfig"])),
        )
        llm = LLMService(user_config=bundle)

        def one_adapter(config):
            nonlocal adapter
            if adapter is None:
                adapter = LLMFactory.create_adapter(config, use_cache=False)
            return adapter

        llm.adapter_factory = one_adapter
        fixes = review.mode in ("both", "fixes") or only_item is not None
        if fixes:
            root, fingerprint = await load_project_workspace(
                project, workspace, workspace_id=workspace, branch_name=review.branch_name, with_fingerprint=True,
                cancel_check=cancel.is_set, **options,
            )
            if fingerprint != review.source_fingerprint:
                raise ReviewError("Le code du projet a changé depuis la préparation de ce suivi. Créez un nouveau suivi.")
            async with _open_workspace(review, root, bundle, llm, cancel, warn) as space:
                await _check_fixes(space, session_factory, review, run_id, only_item)
            if cancel.is_set():
                raise _Stopped
        if review.mode in ("both", "new") and only_item is None:
            async with session_factory() as db:
                review = await db.get(FixReview, review_id)
            await _audit_changes(session_factory, review, run_id, project, cancel, warn)
        await _update(session_factory, review_id, run_id, status=FixReviewStatus.COMPLETED, completed_at=datetime.now(UTC))
    except asyncio.CancelledError as exc:
        await _release(session_factory, review_id, run_id, FixReviewStatus.CANCELLED, None)
        if not cancel.is_set() and not isinstance(exc, _Stopped):
            raise
    except Exception as exc:
        if isinstance(exc, BaseExceptionGroup):
            exc = exc.exceptions[0]
        if cancel.is_set() or isinstance(exc, _Stopped):
            await _release(session_factory, review_id, run_id, FixReviewStatus.CANCELLED, None)
        else:
            log = logger.warning if isinstance(exc, ReviewError) or is_recoverable_error(exc) else logger.exception
            log("Suivi %s arrêté : %s", review_id, exc)
            await _release(session_factory, review_id, run_id, FixReviewStatus.FAILED, _describe(exc))
    finally:
        watcher.cancel()
        if adapter is not None and hasattr(adapter, "close"):
            await adapter.close()
        await asyncio.to_thread(cleanup_workspace, workspace)


async def _release(session_factory, review_id, run_id, status, error) -> None:
    """Fermer un suivi interrompu : les résultats obtenus restent, le reste pourra être repris."""
    async with session_factory() as db:
        done = await db.execute(
            update(FixReview).where(FixReview.id == review_id, FixReview.run_id == run_id).values(
                status=status, error_message=error, completed_at=datetime.now(UTC)
            )
        )
        if done.rowcount:
            await db.execute(
                update(FixReviewItem).where(FixReviewItem.review_id == review_id, FixReviewItem.status == "running")
                .values(status="pending")
            )
        await db.commit()


async def recover_interrupted_reviews(db: AsyncSession, owner_alive) -> None:
    """Au démarrage : un suivi coupé par un redémarrage peut être repris."""
    rows = await db.scalars(
        select(FixReview).where(
            FixReview.status.in_((FixReviewStatus.PREPARING, FixReviewStatus.RUNNING)), FixReview.id.not_in(select(QueueTicket.work_id).where(QueueTicket.started_at.is_(None)))
        ).with_for_update(skip_locked=True)
    )
    for review in rows:
        if review.owner and await owner_alive(review.owner):
            continue
        preparing = review.status == FixReviewStatus.PREPARING
        review.status, review.completed_at = FixReviewStatus.FAILED, datetime.now(UTC)
        review.error_message = (
            "Préparation interrompue par le redémarrage du service. Créez un nouveau suivi." if preparing
            else "Suivi interrompu par le redémarrage du service. Les résultats obtenus sont gardés, vous pouvez reprendre."
        )
        await db.execute(
            update(FixReviewItem).where(FixReviewItem.review_id == review.id, FixReviewItem.status == "running")
            .values(status="pending")
        )
