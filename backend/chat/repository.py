from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from chat.models import ChatConversation


class ChatRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def conversation_exists(self, *, conversation_id: UUID) -> bool:
        stmt = select(ChatConversation.conversation_id).where(
            ChatConversation.conversation_id == conversation_id
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def get_conversation_by_user(
        self,
        *,
        conversation_id: UUID,
        user_id: UUID,
    ) -> ChatConversation | None:
        stmt = select(ChatConversation).where(
            ChatConversation.conversation_id == conversation_id,
            ChatConversation.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_conversation(
        self,
        *,
        conversation_id: UUID,
        user_id: UUID,
    ) -> ChatConversation:
        conversation = ChatConversation(
            conversation_id=conversation_id,
            user_id=user_id,
        )
        self.session.add(conversation)
        await self.session.flush()
        await self.session.refresh(conversation)
        return conversation

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
