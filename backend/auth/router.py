from fastapi import APIRouter, Depends, HTTPException, status

from auth.dependencies import get_auth_service
from auth.schemas import (
    AuthResponse,
    LoginUserRequest,
    OperationMessageResponse,
    RefreshAccessTokenRequest,
    RegisterUserRequest,
    ResetPasswordRequest,
    SendRegisterCodeRequest,
    SendResetPasswordCodeRequest,
    VerificationCodeSentResponse,
)
from auth.service import AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/send-register-code", response_model=VerificationCodeSentResponse)
async def send_register_code(
    payload: SendRegisterCodeRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> VerificationCodeSentResponse:
    try:
        return await auth_service.send_register_code(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/send-reset-password-code", response_model=VerificationCodeSentResponse)
async def send_reset_password_code(
    payload: SendResetPasswordCodeRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> VerificationCodeSentResponse:
    try:
        return await auth_service.send_reset_password_code(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: RegisterUserRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    try:
        return await auth_service.register_user(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/login", response_model=AuthResponse)
async def login_user(
    payload: LoginUserRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    try:
        return await auth_service.login_user(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@router.post("/reset-password", response_model=OperationMessageResponse)
async def reset_password(
    payload: ResetPasswordRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> OperationMessageResponse:
    try:
        return await auth_service.reset_password(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/refresh", response_model=AuthResponse)
async def refresh_access_token(
    payload: RefreshAccessTokenRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    try:
        return await auth_service.refresh_access_token(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
