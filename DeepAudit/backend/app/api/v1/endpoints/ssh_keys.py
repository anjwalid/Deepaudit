"""
SSH密钥管理API端点
"""

import asyncio
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api import deps
from app.core.encryption import decrypt_sensitive_data, encrypt_sensitive_data
from app.db.session import get_db
from app.models.user import User
from app.models.user_config import UserConfig
from app.services.git_ssh_service import GitSSHOperations, SSHKeyService, clear_known_hosts
from app.utils.git_transport import ssh_target

router = APIRouter()
logger = logging.getLogger(__name__)


# Schemas
class SSHKeyGenerateResponse(BaseModel):
    public_key: str
    message: str


class SSHKeyResponse(BaseModel):
    has_key: bool
    public_key: str | None = None
    fingerprint: str | None = None


class SSHKeyTestRequest(BaseModel):
    repo_url: str


class SSHKeyTestResponse(BaseModel):
    success: bool
    message: str
    output: str | None = None


@router.post("/generate", response_model=SSHKeyGenerateResponse)
async def generate_ssh_key(
    *,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    生成新的SSH密钥对

    生成RSA 4096格式的SSH密钥对，私钥加密存储在用户配置中，公钥返回给用户
    """
    try:
        # 生成SSH密钥对 (RSA 4096)
        private_key, public_key = SSHKeyService.generate_rsa_key(key_size=4096)

        # 获取或创建用户配置
        result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
        user_config = result.scalar_one_or_none()

        if not user_config:
            user_config = UserConfig(user_id=current_user.id, llm_config="{}", other_config="{}")
            db.add(user_config)

        # 解析现有的other_config
        other_config = json.loads(user_config.other_config) if user_config.other_config else {}

        # 加密并存储私钥
        encrypted_private_key = encrypt_sensitive_data(private_key)
        other_config["sshPrivateKey"] = encrypted_private_key
        other_config["sshPublicKey"] = public_key  # 公钥不需要加密

        # 更新配置
        user_config.other_config = json.dumps(other_config)

        await db.commit()

        # 计算公钥指纹
        fingerprint = SSHKeyService.get_public_key_fingerprint(public_key)

        return {
            "public_key": public_key,
            "fingerprint": fingerprint,
            "message": "Clé SSH générée. Ajoutez la clé publique à votre compte GitHub/GitLab",
        }

    except Exception as e:
        logger.error(f"Failed to generate SSH key for user {current_user.id}: {e}")
        raise HTTPException(status_code=500, detail="Échec de la génération de la clé SSH. Réessayez plus tard") from e


@router.get("/", response_model=SSHKeyResponse)
async def get_ssh_key(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    获取当前用户的SSH公钥
    """
    try:
        # 获取用户配置
        result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
        user_config = result.scalar_one_or_none()

        if not user_config or not user_config.other_config:
            return {"has_key": False}

        # 解析配置
        other_config = json.loads(user_config.other_config)

        if "sshPublicKey" in other_config:
            public_key = other_config["sshPublicKey"]
            fingerprint = SSHKeyService.get_public_key_fingerprint(public_key)

            return {"has_key": True, "public_key": public_key, "fingerprint": fingerprint}
        else:
            return {"has_key": False}

    except Exception as e:
        logger.error(f"Failed to get SSH key for user {current_user.id}: {e}")
        raise HTTPException(status_code=500, detail="Échec de la récupération de la clé SSH. Réessayez plus tard") from e


@router.delete("/")
async def delete_ssh_key(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
) -> Any:
    """
    删除当前用户的SSH密钥
    """
    try:
        # 获取用户配置
        result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
        user_config = result.scalar_one_or_none()

        if not user_config or not user_config.other_config:
            raise HTTPException(status_code=404, detail="Aucune clé SSH trouvée")

        # 解析配置
        other_config = json.loads(user_config.other_config)

        # 删除SSH密钥
        if "sshPrivateKey" in other_config:
            del other_config["sshPrivateKey"]
        if "sshPublicKey" in other_config:
            del other_config["sshPublicKey"]

        # 更新配置
        user_config.other_config = json.dumps(other_config)
        await db.commit()

        return {"message": "Clé SSH supprimée"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete SSH key for user {current_user.id}: {e}")
        raise HTTPException(status_code=500, detail="Échec de la suppression de la clé SSH. Réessayez plus tard") from e


@router.post("/test", response_model=SSHKeyTestResponse)
async def test_ssh_key(
    *,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(deps.get_current_user),
    test_request: SSHKeyTestRequest,
) -> Any:
    """
    测试SSH密钥是否有效

    Args:
        test_request: 包含repo_url的测试请求
    """
    try:
        await asyncio.to_thread(ssh_target, test_request.repo_url)
    except (ValueError, OSError):
        raise HTTPException(status_code=400, detail="Adresse SSH non valide ou non autorisée") from None
    try:
        # 获取用户配置
        result = await db.execute(select(UserConfig).where(UserConfig.user_id == current_user.id))
        user_config = result.scalar_one_or_none()

        if not user_config or not user_config.other_config:
            raise HTTPException(status_code=404, detail="Aucune clé SSH trouvée. Générez d'abord une clé SSH")

        # 解析配置
        other_config = json.loads(user_config.other_config)

        if "sshPrivateKey" not in other_config:
            raise HTTPException(status_code=404, detail="Aucune clé SSH trouvée. Générez d'abord une clé SSH")

        # 解密私钥
        private_key = decrypt_sensitive_data(other_config["sshPrivateKey"])
        public_key = other_config.get("sshPublicKey", "")

        # 验证密钥对是否匹配
        is_valid = SSHKeyService.verify_key_pair(private_key, public_key)
        logger.debug(f"Key pair validation result: {is_valid}")

        if not is_valid:
            return {
                "success": False,
                "message": "Échec de la vérification de la paire de clés : les clés privée et publique ne correspondent pas",
                "output": "Générez une nouvelle clé SSH",
            }

        # 测试SSH连接
        result = await asyncio.to_thread(
            GitSSHOperations.test_ssh_key, test_request.repo_url, private_key
        )

        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to test SSH key for user {current_user.id}: {e}")
        raise HTTPException(status_code=500, detail="Échec du test de la clé SSH. Réessayez plus tard") from e


@router.delete("/known-hosts")
async def clear_known_hosts_file(
    current_user: User = Depends(deps.get_current_admin),
) -> Any:
    """
    清理known_hosts文件

    清空SSH known_hosts文件中保存的所有主机密钥。
    下次连接时会重新接受并保存新的host key。
    """
    try:
        success = clear_known_hosts()

        if success:
            return {
                "success": True,
                "message": "Fichier known_hosts effacé. Les clés d'hôte seront réenregistrées à la prochaine connexion",
            }
        else:
            raise HTTPException(status_code=500, detail="Échec de l'effacement du fichier known_hosts")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to clear known_hosts for user {current_user.id}: {e}")
        raise HTTPException(status_code=500, detail="Échec de l'effacement. Réessayez plus tard") from e
