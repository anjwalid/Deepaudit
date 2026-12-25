"""
数据库初始化模块
检查旧版演示凭据并初始化系统模板
"""

import json
import logging
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.config import settings
from app.core.permissions import SYSTEM_ROLES, resolve_system_role
from app.core.security import get_password_hash, verify_password
from app.models.analysis import InstantAnalysis
from app.models.audit import AuditIssue, AuditTask
from app.models.project import Project
from app.models.user import User

logger = logging.getLogger(__name__)

# 仅用于识别升级前生成的账户。
LEGACY_DEMO_EMAIL = "demo@example.com"
LEGACY_DEMO_PASSWORD = "demo123"


async def create_demo_data(db: AsyncSession, user: User) -> None:
    """
    为演示用户创建演示数据，用于仪表盘展示
    """
    # 检查是否已有演示数据
    result = await db.execute(select(Project).where(Project.owner_id == user.id))
    existing_projects = result.scalars().all()
    if existing_projects:
        logger.info("Les données de démonstration existent déjà, création ignorée")
        return

    logger.info("Création des données de démonstration...")
    now = datetime.now(UTC)

    # ==================== 创建演示项目 ====================
    projects_data = [
        {
            "name": "Backend e-commerce",
            "description": "Service backend e-commerce basé sur Spring Boot : gestion des utilisateurs, des produits et des commandes",
            "source_type": "repository",
            "repository_url": "https://github.com/example/ecommerce-backend",
            "repository_type": "github",
            "default_branch": "main",
            "programming_languages": json.dumps(["Java", "SQL"]),
        },
        {
            "name": "Application mobile",
            "description": "Application mobile multiplateforme React Native pour iOS et Android",
            "source_type": "repository",
            "repository_url": "https://github.com/example/mobile-app",
            "repository_type": "github",
            "default_branch": "develop",
            "programming_languages": json.dumps(["TypeScript", "JavaScript"]),
        },
        {
            "name": "Plateforme d'analyse de données",
            "description": "Plateforme Python d'analyse et de visualisation de données, avec modèles d'apprentissage automatique",
            "source_type": "zip",
            "repository_url": None,
            "repository_type": "other",
            "default_branch": "main",
            "programming_languages": json.dumps(["Python"]),
        },
        {
            "name": "Passerelle de microservices",
            "description": "Passerelle API haute performance en Go : limitation de débit, disjoncteur, répartition de charge",
            "source_type": "repository",
            "repository_url": "https://gitlab.com/example/api-gateway",
            "repository_type": "gitlab",
            "default_branch": "master",
            "programming_languages": json.dumps(["Go"]),
        },
        {
            "name": "Service client intelligent",
            "description": "Service client basé sur le NLP : dialogues à plusieurs tours, reconnaissance d'intention et base de connaissances",
            "source_type": "repository",
            "repository_url": "https://github.com/example/smart-customer-service",
            "repository_type": "github",
            "default_branch": "main",
            "programming_languages": json.dumps(["Python", "JavaScript"]),
        },
        {
            "name": "Portefeuille blockchain",
            "description": "Portefeuille de cryptomonnaies multi-chaînes : stockage et transfert d'ETH, BTC et autres",
            "source_type": "zip",
            "repository_url": None,
            "repository_type": "other",
            "default_branch": "main",
            "programming_languages": json.dumps(["Rust", "TypeScript"]),
        },
    ]

    projects = []
    for i, pdata in enumerate(projects_data):
        project = Project(
            owner_id=user.id, is_active=True, created_at=now - timedelta(days=30 - i * 5), **pdata
        )
        db.add(project)
        projects.append(project)

    await db.flush()
    logger.info(f"✓ Création de {len(projects)} projets de démonstration")

    # ==================== 创建审计任务和问题 ====================
    tasks_data = [
        # 项目1: 电商平台后端
        {
            "project_idx": 0,
            "status": "completed",
            "days_ago": 25,
            "files": 156,
            "lines": 12500,
            "issues": 23,
            "score": 72.5,
        },
        {
            "project_idx": 0,
            "status": "completed",
            "days_ago": 15,
            "files": 162,
            "lines": 13200,
            "issues": 18,
            "score": 78.3,
        },
        {
            "project_idx": 0,
            "status": "completed",
            "days_ago": 5,
            "files": 168,
            "lines": 14100,
            "issues": 12,
            "score": 85.2,
        },
        # 项目2: 移动端 App
        {
            "project_idx": 1,
            "status": "completed",
            "days_ago": 20,
            "files": 89,
            "lines": 8900,
            "issues": 15,
            "score": 68.7,
        },
        {
            "project_idx": 1,
            "status": "completed",
            "days_ago": 8,
            "files": 95,
            "lines": 9500,
            "issues": 8,
            "score": 82.1,
        },
        {
            "project_idx": 1,
            "status": "completed",
            "days_ago": 1,
            "files": 98,
            "lines": 9800,
            "issues": 6,
            "score": 84.5,
        },
        # 项目3: 数据分析平台
        {
            "project_idx": 2,
            "status": "completed",
            "days_ago": 12,
            "files": 45,
            "lines": 5600,
            "issues": 9,
            "score": 76.4,
        },
        {
            "project_idx": 2,
            "status": "completed",
            "days_ago": 2,
            "files": 52,
            "lines": 6200,
            "issues": 5,
            "score": 88.9,
        },
        # 项目4: 微服务网关
        {
            "project_idx": 3,
            "status": "completed",
            "days_ago": 18,
            "files": 78,
            "lines": 9200,
            "issues": 11,
            "score": 74.8,
        },
        {
            "project_idx": 3,
            "status": "failed",
            "days_ago": 3,
            "files": 0,
            "lines": 0,
            "issues": 0,
            "score": 0,
        },
        # 项目5: 智能客服系统
        {
            "project_idx": 4,
            "status": "completed",
            "days_ago": 22,
            "files": 134,
            "lines": 15800,
            "issues": 19,
            "score": 71.2,
        },
        {
            "project_idx": 4,
            "status": "completed",
            "days_ago": 10,
            "files": 142,
            "lines": 16500,
            "issues": 14,
            "score": 79.6,
        },
        {
            "project_idx": 4,
            "status": "completed",
            "days_ago": 1,
            "files": 148,
            "lines": 17200,
            "issues": 7,
            "score": 86.8,
        },
        # 项目6: 区块链钱包
        {
            "project_idx": 5,
            "status": "completed",
            "days_ago": 16,
            "files": 67,
            "lines": 8400,
            "issues": 16,
            "score": 65.3,
        },
        {
            "project_idx": 5,
            "status": "completed",
            "days_ago": 6,
            "files": 72,
            "lines": 9100,
            "issues": 9,
            "score": 77.5,
        },
    ]

    tasks = []
    for tdata in tasks_data:
        task_time = now - timedelta(days=tdata["days_ago"])
        task = AuditTask(
            project_id=projects[tdata["project_idx"]].id,
            created_by=user.id,
            task_type="full_scan",
            status=tdata["status"],
            branch_name="main",
            total_files=tdata["files"],
            scanned_files=tdata["files"] if tdata["status"] == "completed" else 0,
            total_lines=tdata["lines"],
            issues_count=tdata["issues"],
            quality_score=tdata["score"],
            started_at=task_time,
            completed_at=task_time + timedelta(minutes=5)
            if tdata["status"] == "completed"
            else None,
            created_at=task_time,
        )
        db.add(task)
        tasks.append(task)

    await db.flush()
    logger.info(f"✓ Création de {len(tasks)} tâches d'audit")

    # ==================== 创建审计问题 ====================
    issue_templates = [
        {
            "type": "security",
            "severity": "critical",
            "title": "Vulnérabilité d'injection SQL",
            "file": "UserService.java",
            "line": 45,
        },
        {
            "type": "security",
            "severity": "high",
            "title": "Secret codé en dur",
            "file": "config/secrets.py",
            "line": 12,
        },
        {
            "type": "security",
            "severity": "high",
            "title": "Risque de cross-site scripting (XSS)",
            "file": "components/Comment.tsx",
            "line": 78,
        },
        {
            "type": "security",
            "severity": "medium",
            "title": "Génération de nombres aléatoires non sécurisée",
            "file": "utils/token.go",
            "line": 23,
        },
        {
            "type": "bug",
            "severity": "high",
            "title": "Risque de pointeur nul",
            "file": "OrderController.java",
            "line": 156,
        },
        {
            "type": "bug",
            "severity": "medium",
            "title": "Accès hors limites d'un tableau",
            "file": "DataProcessor.py",
            "line": 89,
        },
        {
            "type": "bug",
            "severity": "low",
            "title": "Rejet de Promise non géré",
            "file": "api/client.ts",
            "line": 34,
        },
        {
            "type": "performance",
            "severity": "medium",
            "title": "Problème de requêtes N+1",
            "file": "ProductRepository.java",
            "line": 67,
        },
        {
            "type": "performance",
            "severity": "low",
            "title": "Rendus répétés inutiles",
            "file": "pages/Dashboard.tsx",
            "line": 112,
        },
        {
            "type": "style",
            "severity": "low",
            "title": "Fonction trop longue, à découper",
            "file": "services/payment.go",
            "line": 45,
        },
        {
            "type": "maintainability",
            "severity": "medium",
            "title": "Bloc de code dupliqué",
            "file": "handlers/auth.go",
            "line": 78,
        },
        {
            "type": "maintainability",
            "severity": "low",
            "title": "Gestion des erreurs absente",
            "file": "utils/http.py",
            "line": 56,
        },
    ]

    issue_count = 0
    for task in tasks:
        if task.status != "completed" or task.issues_count == 0:
            continue

        # 为每个完成的任务创建问题
        num_issues = min(task.issues_count, len(issue_templates))
        for i in range(num_issues):
            template = issue_templates[i % len(issue_templates)]
            issue = AuditIssue(
                task_id=task.id,
                file_path=f"src/{template['file']}",
                line_number=template["line"] + i * 10,
                issue_type=template["type"],
                severity=template["severity"],
                title=template["title"],
                message=template["title"],
                description=f"Dans le fichier {template['file']}, ligne {template['line'] + i * 10}, problème détecté : {template['title']}. Cela peut entraîner un risque de sécurité ou une anomalie du programme.",
                suggestion="Faites une revue de code et corrigez ce problème. Consultez les normes de sécurité applicables pour la correction détaillée.",
                status="open" if i % 3 != 0 else "resolved",
                resolved_by=user.id if i % 3 == 0 else None,
                resolved_at=now - timedelta(days=i) if i % 3 == 0 else None,
                created_at=task.created_at,
            )
            db.add(issue)
            issue_count += 1

    await db.flush()
    logger.info(f"✓ Création de {issue_count} problèmes d'audit")

    # ==================== 创建即时分析记录 ====================
    analyses_data = [
        {"lang": "Python", "issues": 3, "score": 75.5, "days_ago": 10},
        {"lang": "JavaScript", "issues": 5, "score": 68.2, "days_ago": 8},
        {"lang": "Java", "issues": 2, "score": 82.1, "days_ago": 6},
        {"lang": "Go", "issues": 1, "score": 91.3, "days_ago": 4},
        {"lang": "TypeScript", "issues": 4, "score": 72.8, "days_ago": 2},
        {"lang": "Python", "issues": 0, "score": 95.0, "days_ago": 1},
    ]

    for adata in analyses_data:
        analysis = InstantAnalysis(
            user_id=user.id,
            language=adata["lang"],
            code_content="# Code de démonstration\nprint('Hello, World!')",
            analysis_result=json.dumps({"issues": [], "summary": "Résultat d'analyse de démonstration"}),
            issues_count=adata["issues"],
            quality_score=adata["score"],
            analysis_time=2.5,
            created_at=now - timedelta(days=adata["days_ago"]),
        )
        db.add(analysis)

    await db.flush()
    logger.info(f"✓ Création de {len(analyses_data)} enregistrements d'analyse instantanée")

    await db.commit()
    logger.info("✓ Données de démonstration créées")


async def disable_legacy_credentials(db: AsyncSession) -> None:
    # 管理员可以修改邮箱，因此也检查已改名的旧版演示管理员。
    users = await db.scalars(
        select(User)
        .where(
            or_(User.email == LEGACY_DEMO_EMAIL, User.role == "admin", User.is_superuser.is_(True)),
        )
        .order_by(User.id)
        .with_for_update()
    )
    for user in users:
        if verify_password(LEGACY_DEMO_PASSWORD, user.hashed_password):
            user.is_active = False
            user.hashed_password = get_password_hash(secrets.token_urlsafe(32))
            # Re-enabling the account later must not revive a session issued to the demo password.
            user.token_version = User.token_version + 1
            logger.warning("Comptes utilisant encore l'ancien mot de passe par défaut désactivés")
    # 即使部署者还未配置新管理员，也要先使旧凭据失效。
    await db.commit()


async def reconcile_user_roles(db: AsyncSession) -> None:
    """Only the legacy superuser flag can grant admin during an upgrade."""
    async with db.begin():
        users = await db.scalars(
            select(User)
            .where(
                or_(
                    User.role.is_(None),
                    User.role.not_in(SYSTEM_ROLES),
                    User.is_superuser.is_(None),
                    and_(User.is_superuser.is_(True), User.role != "admin"),
                    and_(User.is_superuser.is_(False), User.role == "admin"),
                )
            )
            .order_by(User.id)
            .with_for_update()
        )
        for user in users:
            if user.role == "admin" and not user.is_superuser:
                logger.warning("Indicateurs d'administrateur incohérents pour l'utilisateur %s, rétrogradé en membre", user.id)
                user.token_version = User.token_version + 1
            user.role, user.is_superuser = resolve_system_role(None, bool(user.is_superuser))


async def ensure_admin(db: AsyncSession) -> None:
    async with db.begin():
        # PostgreSQL 默认使用 READ COMMITTED。串行化多个后端副本的首次初始化。
        if db.get_bind().dialect.name == "postgresql":
            await db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
        active_admin = await db.scalar(
            select(User.id).where(User.is_active.is_(True), User.role == "admin").limit(1)
        )
        if active_admin is not None:
            return

        email = settings.BOOTSTRAP_ADMIN_EMAIL
        secret = settings.BOOTSTRAP_ADMIN_PASSWORD
        if not email or not secret:
            raise RuntimeError(
                "Aucun administrateur disponible. Configurez BOOTSTRAP_ADMIN_EMAIL et BOOTSTRAP_ADMIN_PASSWORD"
            )
        password = secret.get_secret_value()
        if len(password.strip()) < 12 or len(password.encode("utf-8")) > 72:
            raise RuntimeError("Le mot de passe administrateur initial doit contenir au moins 12 caractères et ne pas dépasser 72 octets UTF-8")
        if await db.scalar(select(User.id).where(User.email == email)) is not None:
            raise RuntimeError("L'adresse e-mail administrateur initiale est déjà utilisée. Choisissez-en une autre pour BOOTSTRAP_ADMIN_EMAIL")

        db.add(
            User(
                email=email,
                hashed_password=get_password_hash(password),
                full_name="Administrator",
                role="admin",
                is_active=True,
                is_superuser=True,
            )
        )


async def init_db(db: AsyncSession) -> None:
    """初始化管理员、系统模板和规则。"""
    await disable_legacy_credentials(db)
    await reconcile_user_roles(db)
    await ensure_admin(db)

    # 初始化系统模板和规则
    try:
        from app.services.init_templates import init_templates_and_rules

        await init_templates_and_rules(db)
    except Exception as e:
        logger.warning(f"Initialisation des modèles et des règles ignorée : {e}")

    logger.info("Initialisation de la base de données terminée")
