"""Security-hardened workspace loader for ZIP and Git repository projects."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from app.models.project import Project
from app.services.archive import MAX_ARCHIVE_BYTES, ArchiveError, extract_zip
from app.services.git_ssh_service import GitSSHOperations, is_valid_branch_name, run_git_clone
from app.utils.async_utils import prepare_in_thread
from app.utils.git_transport import git_http_client, gitblit_http_remote, validate_git_url
from app.utils.repo_utils import basic_auth_header, bitbucket_git_credentials, parse_repository_url

logger = logging.getLogger(__name__)
_WORKSPACE_ROOT = Path("/tmp/deepaudit")


def _extract_workspace(archive, destination, with_fingerprint, *, cancel_check):
    digest = sha256()
    if with_fingerprint:
        archive.seek(0)
        while chunk := archive.read(1024 * 1024):
            if cancel_check():
                raise asyncio.CancelledError
            digest.update(chunk)
        archive.seek(0)
    with zipfile.ZipFile(archive, "r") as zip_ref:
        extract_zip(zip_ref, destination, cancel_check=cancel_check)
    return digest.hexdigest() if with_fingerprint else None


def workspace_fingerprint(root: Path) -> str:
    """Identify a checkout, or the contents of a directory supplied by a custom loader."""
    if (root / ".git").exists():
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", head):
            raise ValueError("Invalid Git HEAD")
        return head
    digest = sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            content = sha256(os.fsencode(os.readlink(path))).digest()
            kind = b"link"
        elif path.is_file():
            file_hash = sha256()
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    file_hash.update(chunk)
            content, kind = file_hash.digest(), b"file"
        else:
            continue
        digest.update(kind + b"\0" + os.fsencode(path.relative_to(root)) + b"\0" + content)
    return digest.hexdigest()


def validate_branch_name(branch: str) -> bool:
    """Validate Git branch ref safety (prevents path traversal and flag injection)."""
    return bool(branch and len(branch) <= 256 and branch.isascii() and is_valid_branch_name(branch))


async def load_project_workspace(
    project: Project,
    task_id: str,
    *,
    branch_name: str | None = None,
    github_token: str | None = None,
    gitlab_token: str | None = None,
    gitea_token: str | None = None,
    bitbucket_token: str | None = None,
    gitblit_token: str | None = None,
    ssh_private_key: str | None = None,
    cancel_check: Callable[[], bool] | None = None,
    git_clone_fn: Callable[..., subprocess.CompletedProcess] = run_git_clone,
    with_fingerprint: bool = False,
    workspace_id: str | None = None,
    commit: str | None = None,
) -> str | tuple[str, str]:
    """Materialize a project's ZIP archive or Git repository into an isolated task directory."""

    def check_cancelled() -> None:
        if cancel_check and cancel_check():
            raise asyncio.CancelledError("Tâche annulée")

    base_path = f"{_WORKSPACE_ROOT}/{workspace_id or task_id}"
    if os.path.exists(base_path):
        shutil.rmtree(base_path)
    os.makedirs(base_path, exist_ok=True)
    check_cancelled()
    fingerprint = None

    if project.source_type == "zip":
        from app.services.zip_storage import open_project_zip

        try:
            check_cancelled()
            async with open_project_zip(project.id, project.owner_id) as archive:
                fingerprint = await prepare_in_thread(
                    _extract_workspace,
                    archive,
                    base_path,
                    with_fingerprint,
                    cancel_check=cancel_check,
                )
            logger.info("Extracted ZIP project %s to %s", project.id, base_path)
        except FileNotFoundError:
            raise RuntimeError(f"Fichier ZIP du projet introuvable : {project.id}") from None
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("Failed to extract ZIP for project %s: %s", project.id, exc)
            raise RuntimeError(f"Impossible de décompresser les fichiers du projet : {exc}") from exc

    elif project.source_type == "repository" and project.repository_url:
        repo_url = project.repository_url
        repo_type = project.repository_type or "other"
        is_ssh_url = GitSSHOperations.is_ssh_url(repo_url)
        repo_info = None
        origin = ""
        url_credentials = None
        git_env = None
        if repo_url.lower().startswith(("http://", "https://")) and repo_type in (
            "github",
            "gitlab",
            "gitea",
            "bitbucket",
        ):
            repo_info = parse_repository_url(repo_url, repo_type)
        if repo_type == "gitblit" and not is_ssh_url:
            repo_url, git_env = await asyncio.to_thread(
                gitblit_http_remote, repo_url, gitblit_token
            )
        elif not await asyncio.to_thread(validate_git_url, repo_url, repo_type):
            raise RuntimeError("URL de dépôt non valide ou non autorisée")
        if repo_type == "gitblit" and is_ssh_url and not ssh_private_key:
            raise RuntimeError("Configurez d'abord une clé SSH")
        if repo_info:
            origin = repo_info["server_url"]
            parsed = urlparse(repo_url)
            if parsed.username is not None:
                url_credentials = f"{unquote(parsed.username)}:{unquote(parsed.password or '')}"
            if repo_type == "bitbucket":
                repo_url = f"{origin}/{repo_info['project_path']}.git"
            else:
                repo_url = parsed._replace(netloc=urlparse(origin).netloc).geturl()

        if commit and not (
            repo_info and repo_type in ("github", "gitlab") and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit)
        ):
            raise RuntimeError("Ce dépôt ne permet pas de relire une ancienne version")
        branches_to_try: list[str] = []
        if commit:
            branches_to_try.append(commit)
        elif branch_name:
            if not validate_branch_name(branch_name):
                raise RuntimeError(f"Nom de branche non valide : {branch_name}")
            branches_to_try.append(branch_name)
        elif project.default_branch and validate_branch_name(project.default_branch):
            branches_to_try.append(project.default_branch)
        if not branch_name and not commit:
            for fallback in ("main", "master"):
                if fallback not in branches_to_try:
                    branches_to_try.append(fallback)

        download_success = False
        last_error = ""

        # Pinned repository audits need the commit of the actual checkout. A branch
        # archive has no Git object database and its ZIP encoding can change.
        if not with_fingerprint and repo_info and repo_type in ("github", "gitlab"):
            for branch in branches_to_try:
                check_cancelled()
                if os.path.exists(base_path) and os.listdir(base_path):
                    shutil.rmtree(base_path)
                os.makedirs(base_path, exist_ok=True)

                if repo_type == "github":
                    owner, repo = repo_info["owner"], repo_info["repo"]
                    reference = commit or f"refs/heads/{branch}"
                    zip_url = f"https://github.com/{owner}/{repo}/archive/{reference}.zip"
                    headers = {"Authorization": f"token {github_token}"} if github_token else {}
                else:
                    project_path = quote(repo_info["project_path"], safe="")
                    zip_url = f"{origin}/api/v4/projects/{project_path}/repository/archive.zip?sha={branch}"
                    headers = {"PRIVATE-TOKEN": gitlab_token} if gitlab_token else {}

                zip_temp_path: str | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        prefix="deepaudit-repo-", suffix=".zip", delete=False
                    ) as tmp:
                        zip_temp_path = tmp.name

                    async with git_http_client(timeout=60.0) as client:
                        request = client.build_request("GET", zip_url, headers=headers)
                        resp = await client.send(request, stream=True)
                        try:
                            redirect = resp.next_request
                            if (
                                repo_type == "github"
                                and redirect is not None
                                and redirect.url.scheme == "https"
                                and redirect.url.host == "codeload.github.com"
                                and redirect.url.port is None
                                and not redirect.url.userinfo
                            ):
                                await resp.aclose()
                                resp = await client.send(
                                    client.build_request("GET", redirect.url), stream=True
                                )
                            if resp.status_code != 200:
                                last_error = f"HTTP {resp.status_code}"
                                continue
                            received = 0
                            with open(zip_temp_path, "wb") as target:
                                async for chunk in resp.aiter_bytes(64 * 1024):
                                    received += len(chunk)
                                    if received > MAX_ARCHIVE_BYTES:
                                        raise ArchiveError("L'archive du dépôt dépasse la limite de 500 Mo")
                                    target.write(chunk)
                        finally:
                            await resp.aclose()

                    check_cancelled()
                    with open(zip_temp_path, "rb") as archive:
                        await prepare_in_thread(
                            _extract_workspace, archive, base_path, False, cancel_check=cancel_check
                        )
                    download_success = True
                    break
                except (ArchiveError, asyncio.CancelledError):
                    raise
                except Exception as exc:
                    last_error = str(exc)
                    logger.warning("ZIP archive download failed (branch %s): %s", branch, exc)
                finally:
                    if zip_temp_path:
                        Path(zip_temp_path).unlink(missing_ok=True)

        if commit and not download_success:
            raise RuntimeError(f"Ancienne version introuvable dans le dépôt : {last_error[:200]}")

        # Strategy 2: shallow git clone with origin-scoped auth headers
        if not download_success:
            try:
                git_check = await asyncio.to_thread(
                    subprocess.run, ["git", "--version"], capture_output=True, text=True, timeout=10
                )
                if git_check.returncode != 0:
                    raise RuntimeError("Git n'est pas installé, impossible de cloner le dépôt.")
            except FileNotFoundError as exc:
                raise RuntimeError("Git n'est pas installé, impossible de cloner le dépôt.") from exc
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Délai de détection de Git dépassé") from exc

            git_command = ["git", "-c", "http.followRedirects=false"]
            if repo_info:
                credentials = {
                    "github": f"x-access-token:{github_token}" if github_token else None,
                    "gitlab": f"oauth2:{gitlab_token}" if gitlab_token else None,
                    "gitea": f"{gitea_token}:" if gitea_token else None,
                    "bitbucket": bitbucket_git_credentials(bitbucket_token)
                    if bitbucket_token
                    else None,
                }
                credential = credentials[repo_type] or url_credentials
                if credential:
                    git_env = {
                        **os.environ,
                        "DEEPAUDIT_GIT_AUTH": f"Authorization: {basic_auth_header(credential)}",
                    }
                    git_command.append(
                        f"--config-env=http.{origin}/.extraHeader=DEEPAUDIT_GIT_AUTH"
                    )

            for branch in branches_to_try:
                check_cancelled()
                if os.path.exists(base_path) and os.listdir(base_path):
                    shutil.rmtree(base_path)
                    os.makedirs(base_path, exist_ok=True)
                try:
                    if is_ssh_url and ssh_private_key:
                        res = await prepare_in_thread(
                            GitSSHOperations.clone_repo_with_ssh,
                            repo_url,
                            ssh_private_key,
                            base_path,
                            branch,
                        )
                        if res.get("success"):
                            download_success = True
                            break
                        last_error = res.get("message", "Échec du clonage SSH")
                    else:
                        res = await prepare_in_thread(
                            git_clone_fn,
                            [
                                *git_command,
                                "clone",
                                "--depth",
                                "1",
                                "--branch",
                                branch,
                                "--",
                                repo_url,
                                base_path,
                            ],
                            env=git_env,
                            timeout=120,
                        )
                        if res.returncode == 0:
                            download_success = True
                            break
                        last_error = res.stderr or ""
                except subprocess.TimeoutExpired:
                    last_error = f"Clonage de la branche {branch} : délai dépassé"
                except asyncio.CancelledError:
                    raise

            if not download_success and not branch_name:
                check_cancelled()
                if os.path.exists(base_path) and os.listdir(base_path):
                    shutil.rmtree(base_path)
                    os.makedirs(base_path, exist_ok=True)
                try:
                    if is_ssh_url and ssh_private_key:
                        res = await prepare_in_thread(
                            GitSSHOperations.clone_repo_with_ssh,
                            repo_url,
                            ssh_private_key,
                            base_path,
                        )
                        if res.get("success"):
                            download_success = True
                        else:
                            last_error = res.get("message", "Échec du clonage SSH")
                    else:
                        res = await prepare_in_thread(
                            git_clone_fn,
                            [*git_command, "clone", "--depth", "1", "--", repo_url, base_path],
                            env=git_env,
                            timeout=120,
                        )
                        if res.returncode == 0:
                            download_success = True
                        else:
                            last_error = res.stderr or ""
                except subprocess.TimeoutExpired:
                    last_error = "Délai de clonage dépassé"
                except asyncio.CancelledError:
                    raise

        if not download_success:
            if "Authentication failed" in last_error or "401" in last_error:
                raise RuntimeError("Échec de l'authentification. Vérifiez les identifiants du dépôt")
            if "not found" in last_error.lower() or "404" in last_error:
                raise RuntimeError("Dépôt introuvable ou accès refusé")
            if "Could not resolve host" in last_error:
                raise RuntimeError("Impossible de résoudre le nom d'hôte. Vérifiez la connexion réseau")
            if "Permission denied" in last_error or "403" in last_error:
                raise RuntimeError("Accès refusé. Vérifiez les autorisations du dépôt ou le jeton")
            if repo_type == "bitbucket":
                # Remote Git errors can echo the Authorization header.
                raise RuntimeError("Impossible de cloner le dépôt Bitbucket. Vérifiez l'adresse, la branche et les droits d'accès")
            if repo_type == "gitblit":
                raise RuntimeError("Échec du clonage Gitblit. Vérifiez la branche, l'adresse du dépôt et les droits d'accès")
            raise RuntimeError(f"Échec du clonage du dépôt : {last_error[:200]}")

    if not os.listdir(base_path):
        raise RuntimeError(f"Le dossier du projet est vide, le clonage ou la décompression a peut-être échoué : {base_path}")

    items = os.listdir(base_path)
    real_items = [item for item in items if item not in {"__MACOSX", ".DS_Store"}]
    if ".git" not in items and len(real_items) == 1:
        single_item = os.path.join(base_path, real_items[0])
        if not os.path.islink(single_item) and os.path.isdir(single_item):
            base_path = single_item

    if with_fingerprint:
        return base_path, fingerprint or await asyncio.to_thread(
            workspace_fingerprint, Path(base_path)
        )
    return base_path


def cleanup_workspace(task_id: str) -> None:
    """Remove the temporary workspace directory created for a task."""
    shutil.rmtree(_WORKSPACE_ROOT / task_id, ignore_errors=True)
