from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from auth.models import UserRole


class SendRegisterCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class SendResetPasswordCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class VerificationCodeSentResponse(BaseModel):
    message: str
    expire_seconds: int


class RegisterUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=8, max_length=20)
    verification_code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class LoginUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=8, max_length=20)


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    verification_code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=20)


class OperationMessageResponse(BaseModel):
    message: str


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    role: UserRole
    is_verified: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    access_token_expires_in: int
    refresh_token_expires_in: int


class RefreshAccessTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user: UserRead
    access_token: str = Field(min_length=1)
    refresh_token: str = Field(min_length=1)


class AuthResponse(BaseModel):
    user: UserRead
    tokens: TokenPair
