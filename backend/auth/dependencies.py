from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from auth.repository import AuthRepository
from auth.service import AuthService
from core.config import Settings, get_settings
from infra.db import get_db_session


async def get_auth_repository(
    session: AsyncSession = Depends(get_db_session),
) -> AuthRepository:
    return AuthRepository(session)


def get_auth_service(
    repository: AuthRepository = Depends(get_auth_repository),
    settings: Settings = Depends(get_settings),
) -> AuthService:
    return AuthService(repository=repository, settings=settings)
