from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from core.config import Settings, get_settings


def utc_now_timestamp() -> int:
    return int(datetime.now(timezone.utc).timestamp())


class JWTBearer(HTTPBearer):
    def __init__(self, settings: Settings | None = None, auto_error: bool = True) -> None:
        super().__init__(auto_error=auto_error)
        self.settings = settings or get_settings()

    async def __call__(self, request: Request) -> tuple[bool, UUID]:
        credentials = await super().__call__(request)
        token = self._extract_bearer_token(credentials)
        payload = self._decode_payload(token)
        self._assert_access_token(payload)
        self._assert_not_expired(payload)
        user_id = self._extract_user_id(payload)
        return True, user_id

    def _extract_bearer_token(self, credentials: HTTPAuthorizationCredentials | None) -> str:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authorization 格式必须为 Bearer <token>",
            )

        if not credentials.credentials:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="缺少访问令牌",
            )
        return credentials.credentials

    def _decode_payload(self, token: str) -> dict[str, Any]:
        try:
            payload = jwt.decode(
                token,
                self.settings.auth.jwt_secret,
                algorithms=[self.settings.auth.jwt_algorithm],
                issuer=self.settings.auth.jwt_issuer,
                options={"verify_exp": False},
            )
        except JWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="无效访问令牌",
            ) from exc

        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="访问令牌载荷格式错误",
            )
        return payload

    def _assert_access_token(self, payload: dict[str, Any]) -> None:
        if payload.get("type") != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="令牌类型错误",
            )

    def _assert_not_expired(self, payload: dict[str, Any]) -> None:
        exp = payload.get("exp")
        if not isinstance(exp, int):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="访问令牌缺少过期时间",
            )
        if exp <= utc_now_timestamp():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="访问令牌已过期",
            )

    def _extract_user_id(self, payload: dict[str, Any]) -> UUID:
        subject = payload.get("sub")
        if not isinstance(subject, str):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="访问令牌缺少用户标识",
            )

        try:
            return UUID(subject)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="访问令牌中的用户标识格式错误",
            ) from exc
