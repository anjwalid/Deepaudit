import asyncio
from collections import OrderedDict, deque
from datetime import timedelta
from math import ceil
from threading import Lock
from time import monotonic
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from pydantic import BaseModel, EmailStr, field_validator

from app.api import deps
from app.core import security
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.token import Token
from app.schemas.user import User as UserSchema, _validate_password

router = APIRouter()

_login_attempts: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
_login_attempts_lock = Lock()


def reset_login_rate_limiter() -> None:
    with _login_attempts_lock:
        _login_attempts.clear()


def _limit_login(client_ip: str, email: str) -> None:
    key = (client_ip, email.strip().casefold())
    with _login_attempts_lock:
        now = monotonic()
        cutoff = now - settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
        # Buckets are ordered by their last admitted attempt, including one-off clients.
        while _login_attempts and next(iter(_login_attempts.values()))[-1] <= cutoff:
            _login_attempts.popitem(last=False)
        attempts = _login_attempts.setdefault(key, deque())
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if len(attempts) >= settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Trop de tentatives de connexion. Réessayez plus tard",
                headers={"Retry-After": str(ceil(attempts[0] - cutoff))},
            )
        attempts.append(now)
        _login_attempts.move_to_end(key)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _validate_password(value, minimum=8)

@router.post("/login", response_model=Token)
async def login(
    db: AsyncSession = Depends(get_db),
    form_data: OAuth2PasswordRequestForm = Depends(),
    request: Request = None,
) -> Any:
    """
    OAuth2 compatible token login, get an access token for future requests.
    Username field should contain the email address.
    """
    client_ip = request.client.host if request is not None and request.client else "unknown"
    _limit_login(client_ip, form_data.username)
    result = await db.execute(select(User).where(User.email == form_data.username))
    user = result.scalars().first()
    
    if not user or not await asyncio.to_thread(security.verify_password, form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="E-mail ou mot de passe incorrect")
    elif not user.is_active:
        raise HTTPException(status_code=400, detail="L'utilisateur a été désactivé")

    # updated_at est fixé à lui-même : se connecter ne modifie pas le profil.
    token_version, user_id = user.token_version, user.id
    await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(last_login_at=func.now(), updated_at=User.updated_at)
        .execution_options(synchronize_session=False)
    )
    await db.commit()

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return {
        "access_token": security.create_access_token(
            user_id, expires_delta=access_token_expires, token_version=token_version
        ),
        "token_type": "bearer",
    }

@router.post("/register", response_model=UserSchema)
async def register(
    *,
    db: AsyncSession = Depends(get_db),
    user_in: RegisterRequest,
) -> Any:
    """
    Register a new user.
    """
    if not settings.PUBLIC_REGISTRATION_ENABLED:
        raise HTTPException(status_code=403, detail="L'inscription publique est fermée. Contactez un administrateur pour créer un compte")
    # Check if user already exists
    result = await db.execute(select(User).where(User.email == user_in.email))
    existing_user = result.scalars().first()
    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Cette adresse e-mail est déjà utilisée",
        )
    
    # Create new user
    db_user = User(
        email=user_in.email,
        hashed_password=await asyncio.to_thread(security.get_password_hash, user_in.password),
        full_name=user_in.full_name,
        is_active=True,
        is_superuser=False,
        role="member",
    )
    db.add(db_user)
    await db.commit()
    await db.refresh(db_user)
    return db_user
