from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from chat.repository import ChatRepository
from chat.service import ChatService
from infra.db import get_db_session


async def get_chat_repository(
    session: AsyncSession = Depends(get_db_session),
) -> ChatRepository:
    return ChatRepository(session)


def get_chat_service(
    repository: ChatRepository = Depends(get_chat_repository),
) -> ChatService:
    return ChatService(repository=repository)
