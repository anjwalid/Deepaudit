from pydantic import BaseModel, ConfigDict, EmailStr, field_validator

from app.core.permissions import SystemRole


class UserBase(BaseModel):
    email: EmailStr | None = None
    is_active: bool | None = True
    is_superuser: bool = False
    full_name: str | None = None
    phone: str | None = None
    avatar_url: str | None = None
    role: SystemRole = "member"
    github_username: str | None = None
    gitlab_username: str | None = None


def _validate_password(password: str, minimum: int) -> str:
    if len(password.strip()) < minimum or len(password.encode("utf-8")) > 72:
        raise ValueError(f"Le mot de passe doit contenir au moins {minimum} caractères non blancs et ne pas dépasser 72 octets UTF-8")
    return password


class UserCreate(UserBase):
    email: EmailStr
    password: str
    full_name: str
    role: SystemRole | None = None
    is_superuser: bool | None = None

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _validate_password(value, minimum=6)


class UserUpdate(UserBase):
    role: SystemRole | None = None
    is_superuser: bool | None = None
    is_active: bool | None = None
    password: str | None = None

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str | None) -> str | None:
        return _validate_password(value, minimum=1) if value is not None else None


class UserInDBBase(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_at: object | None = None
    updated_at: object | None = None
    last_login_at: object | None = None


class User(UserInDBBase):
    pass


class UserListResponse(BaseModel):
    users: list[User]
    total: int
    skip: int
    limit: int
