"""Authentication and user account service."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError, UnauthorizedError
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models.user import User
from app.db.repositories.user_repo import UserRepository


@dataclass(slots=True)
class AuthResult:
    user: User
    access_token: str
    token_type: str
    expires_in: int


class AuthService:
    """Handles user registration, login, and profile resolution."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.users = UserRepository(session)

    async def register(
        self,
        *,
        email: str,
        password: str,
        full_name: str | None = None,
    ) -> AuthResult:
        existing = await self.users.get_by_email(email)
        if existing is not None:
            raise ConflictError("An account with this email already exists.", code="email_exists")

        user = await self.users.create(
            email=email,
            hashed_password=hash_password(password),
            full_name=full_name,
        )
        await self.session.commit()
        token, expires_in = create_access_token(user.id, user.email, self.settings)
        return AuthResult(
            user=user,
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
        )

    async def login(self, *, email: str, password: str) -> AuthResult:
        user = await self.users.get_by_email(email)
        if user is None or not verify_password(password, user.hashed_password):
            raise UnauthorizedError("Invalid email or password.", code="invalid_credentials")
        if not user.is_active:
            raise UnauthorizedError("This account has been deactivated.", code="account_inactive")

        token, expires_in = create_access_token(user.id, user.email, self.settings)
        return AuthResult(
            user=user,
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
        )

    async def get_user_by_id(self, user_id: uuid.UUID) -> User:
        user = await self.users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Authenticated user not found or inactive.")
        return user
