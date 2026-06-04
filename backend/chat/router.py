from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from chat.dependencies import get_chat_service
from chat.schemas import ChatConversationMappingRequest, ChatRequest, ChatRequestType
from chat.sse import stream_graph_retry_sse, stream_graph_run_or_restart_sse
from chat.service import ChatService
from core.security import JWTBearer
from graph.server import get_compiled_graph

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


def _ensure_token_user_matches_payload(
    *,
    payload_user_id: UUID,
    auth_result: tuple[bool, UUID],
) -> UUID:
    _, token_user_id = auth_result
    if payload_user_id != token_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="请求中的 user_id 与当前登录用户不一致",
        )
    return token_user_id


@router.post("/conversations", status_code=status.HTTP_200_OK)
async def create_conversation_mapping(
    payload: ChatConversationMappingRequest,
    auth_result: tuple[bool, UUID] = Depends(JWTBearer()),
    chat_service: ChatService = Depends(get_chat_service),
) -> dict[str, str | None]:
    _ensure_token_user_matches_payload(
        payload_user_id=payload.user_id,
        auth_result=auth_result,
    )

    try:
        conversation = await chat_service.create_conversation_mapping(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return {
        "conversation_id": str(conversation.conversation_id),
        "user_id": str(conversation.user_id),
        "message": "会话初始化成功",
    }


@router.post("/agent", status_code=status.HTTP_200_OK)
async def handle_chat_request(
    payload: ChatRequest,
    auth_result: tuple[bool, UUID] = Depends(JWTBearer()),
    chat_service: ChatService = Depends(get_chat_service),
) -> StreamingResponse:
    print("router has access")
    _ensure_token_user_matches_payload(
        payload_user_id=payload.user_id,
        auth_result=auth_result,
    )

    try:
        await chat_service.handle_chat_request(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    print("payload has access")
    graph = await get_compiled_graph()
    print("graph has access")
    if graph is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="LangGraph 初始化失败。",
        )
    if payload.type == ChatRequestType.RETRY:
        event_stream = stream_graph_retry_sse(graph, payload)
    else:
        event_stream = stream_graph_run_or_restart_sse(graph, payload)
    print("event_stream has access")
    return StreamingResponse(
        event_stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
