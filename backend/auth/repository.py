from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from auth.models import EmailVerificationCode, User, UserRole


class AuthRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_user_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_user_by_id(self, user_id) -> User | None:
        stmt = select(User).where(User.id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_user(
        self,
        *,
        email: str,
        password_hash: str,
        role: UserRole = UserRole.USER,
        is_verified: bool = False,
    ) -> User:
        user = User(
            email=email,
            password_hash=password_hash,
            role=role,
            is_verified=is_verified,
        )
        self.session.add(user)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def create_email_verification_code(
        self,
        *,
        email: str,
        code_hash: str,
        expires_at: datetime,
    ) -> EmailVerificationCode:
        record = EmailVerificationCode(
            email=email,
            code_hash=code_hash,
            expires_at=expires_at,
        )
        self.session.add(record)
        await self.session.flush()
        await self.session.refresh(record)
        return record

    async def get_latest_email_verification_code(self, email: str) -> EmailVerificationCode | None:
        stmt = (
            select(EmailVerificationCode)
            .where(
                EmailVerificationCode.email == email,
                EmailVerificationCode.used_at.is_(None),
            )
            .order_by(EmailVerificationCode.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def mark_email_verification_code_as_used(
        self,
        *,
        verification_code: EmailVerificationCode,
        used_at: datetime,
    ) -> EmailVerificationCode:
        verification_code.used_at = used_at
        await self.session.flush()
        await self.session.refresh(verification_code)
        return verification_code

    async def delete_expired_email_verification_codes(self, now: datetime) -> int:
        stmt = delete(EmailVerificationCode).where(EmailVerificationCode.expires_at <= now)
        result = await self.session.execute(stmt)
        return result.rowcount or 0

    async def delete_email_verification_codes_by_email(self, email: str) -> int:
        stmt = delete(EmailVerificationCode).where(EmailVerificationCode.email == email)
        result = await self.session.execute(stmt)
        return result.rowcount or 0

    async def save_refresh_token(
        self,
        *,
        user: User,
        refresh_token_hash: str,
        refresh_token_expires_at: datetime,
        last_login_at: datetime,
    ) -> User:
        user.refresh_token_hash = refresh_token_hash
        user.refresh_token_expires_at = refresh_token_expires_at
        user.last_login_at = last_login_at
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def update_password_hash(self, *, user: User, password_hash: str) -> User:
        user.password_hash = password_hash
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def clear_refresh_token(self, *, user: User) -> User:
        user.refresh_token_hash = None
        user.refresh_token_expires_at = None
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def commit(self) -> None:
        await self.session.commit()
