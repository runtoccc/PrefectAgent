from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid
from hashlib import sha256
from secrets import randbelow
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import aiosmtplib
from jose import JWTError, jwt
from passlib.context import CryptContext

from auth.models import User
from auth.repository import AuthRepository
from auth.schemas import (
    AuthResponse,
    LoginUserRequest,
    OperationMessageResponse,
    RefreshAccessTokenRequest,
    RegisterUserRequest,
    ResetPasswordRequest,
    SendRegisterCodeRequest,
    SendResetPasswordCodeRequest,
    TokenPair,
    UserRead,
    VerificationCodeSentResponse,
)
from core.config import Settings, get_settings

CHINA_TZ = ZoneInfo("Asia/Shanghai")


def utc_now() -> datetime:
    return datetime.now(CHINA_TZ)


class AuthService:
    pwd_context = CryptContext(schemes=["bcrypt_sha256"], deprecated="auto")

    def __init__(
        self,
        repository: AuthRepository,
        settings: Settings | None = None,
        mail_sender: Callable[[str, str, str], Awaitable[None]] | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings or get_settings()
        self.mail_sender = mail_sender or self._send_verification_email

    async def send_register_code(
        self,
        payload: SendRegisterCodeRequest,
    ) -> VerificationCodeSentResponse:
        existing_user = await self.repository.get_user_by_email(payload.email)
        if existing_user is not None:
            raise ValueError("该邮箱已注册")

        return await self._issue_email_code(
            email=payload.email,
            scene="register",
        )

    async def send_reset_password_code(
        self,
        payload: SendResetPasswordCodeRequest,
    ) -> VerificationCodeSentResponse:
        existing_user = await self.repository.get_user_by_email(payload.email)
        if existing_user is None:
            raise ValueError("该邮箱未注册")

        return await self._issue_email_code(
            email=payload.email,
            scene="reset_password",
        )

    async def register_user(self, payload: RegisterUserRequest) -> AuthResponse:
        existing_user = await self.repository.get_user_by_email(payload.email)
        if existing_user is not None:
            raise ValueError("该邮箱已注册")

        await self._consume_email_verification_code(
            email=payload.email,
            verification_code=payload.verification_code,
        )
        password_hash = self.hash_password(payload.password)
        user = await self.repository.create_user(
            email=payload.email,
            password_hash=password_hash,
            is_verified=True,
        )

        token_pair = self._issue_tokens_for_user(
            user_id=user.id,
            user_email=user.email,
            user_role=user.role.value,
        )
        user = await self.repository.save_refresh_token(
            user=user,
            refresh_token_hash=self.hash_token(token_pair.refresh_token),
            refresh_token_expires_at=self._refresh_token_expiry_datetime(),
            last_login_at=utc_now(),
        )
        await self.repository.commit()
        return self._build_auth_response(user=UserRead.model_validate(user), tokens=token_pair)

    async def reset_password(self, payload: ResetPasswordRequest) -> OperationMessageResponse:
        user = await self.repository.get_user_by_email(payload.email)
        if user is None:
            raise ValueError("该邮箱未注册")

        await self._consume_email_verification_code(
            email=payload.email,
            verification_code=payload.verification_code,
        )
        updated_user = await self.repository.update_password_hash(
            user=user,
            password_hash=self.hash_password(payload.new_password),
        )
        await self.repository.clear_refresh_token(user=updated_user)
        await self.repository.commit()
        return OperationMessageResponse(message="密码重置成功，请重新登录")

    async def login_user(self, payload: LoginUserRequest) -> AuthResponse:
        user = await self.repository.get_user_by_email(payload.email)
        if user is None or not self.verify_password(payload.password, user.password_hash):
            raise ValueError("邮箱或密码错误")
        if not user.is_verified:
            raise ValueError("邮箱未验证，请先完成邮箱验证")

        token_pair = self._issue_tokens_for_user(
            user_id=user.id,
            user_email=user.email,
            user_role=user.role.value,
        )
        user = await self.repository.save_refresh_token(
            user=user,
            refresh_token_hash=self.hash_token(token_pair.refresh_token),
            refresh_token_expires_at=self._refresh_token_expiry_datetime(),
            last_login_at=utc_now(),
        )
        await self.repository.commit()
        return self._build_auth_response(user=UserRead.model_validate(user), tokens=token_pair)

    async def refresh_access_token(self, payload: RefreshAccessTokenRequest) -> AuthResponse:
        user = await self.repository.get_user_by_id(payload.user.id)
        if user is None:
            raise ValueError("用户不存在")

        user_read = UserRead.model_validate(user)
        self._assert_request_user_matches_token_user(
            request_user=payload.user,
            actual_user=user_read,
        )

        refresh_payload = self._decode_token(payload.refresh_token, token_name="refresh_token")
        self._assert_token_claims_match_user(
            token_payload=refresh_payload,
            expected_user=user_read,
            expected_token_type="refresh",
        )
        self._assert_not_expired(refresh_payload, token_name="refresh_token")
        self._assert_refresh_token_matches_user(
            user=user,
            refresh_token=payload.refresh_token,
        )

        access_payload = self._decode_token(payload.access_token, token_name="access_token")
        self._assert_token_claims_match_user(
            token_payload=access_payload,
            expected_user=user_read,
            expected_token_type="access",
        )

        if not self._is_token_expired(access_payload):
            return self._build_auth_response(
                user=user_read,
                tokens=self._build_token_pair(
                    access_token=payload.access_token,
                    access_payload=access_payload,
                    refresh_token=payload.refresh_token,
                    refresh_payload=refresh_payload,
                ),
            )

        new_access_token = self._create_access_token(
            user_id=user_read.id,
            user_email=user_read.email,
            user_role=user_read.role.value,
        )
        new_access_payload = self._decode_token(new_access_token, token_name="access_token")
        return self._build_auth_response(
            user=user_read,
            tokens=self._build_token_pair(
                access_token=new_access_token,
                access_payload=new_access_payload,
                refresh_token=payload.refresh_token,
                refresh_payload=refresh_payload,
            ),
        )

    def hash_password(self, password: str) -> str:
        return self.pwd_context.hash(password)

    def verify_password(self, plain_password: str, password_hash: str) -> bool:
        return self.pwd_context.verify(plain_password, password_hash)

    def hash_token(self, token: str) -> str:
        return sha256(token.encode("utf-8")).hexdigest()

    def hash_verification_code(self, code: str) -> str:
        return sha256(code.encode("utf-8")).hexdigest()

    def _build_auth_response(self, *, user: UserRead, tokens: TokenPair) -> AuthResponse:
        return AuthResponse(user=user, tokens=tokens)

    def _build_token_pair(
        self,
        *,
        access_token: str,
        access_payload: dict[str, Any],
        refresh_token: str,
        refresh_payload: dict[str, Any],
    ) -> TokenPair:
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            access_token_expires_in=self._get_remaining_seconds(access_payload, token_name="access_token"),
            refresh_token_expires_in=self._get_remaining_seconds(
                refresh_payload,
                token_name="refresh_token",
            ),
        )

    def _decode_token(self, token: str, *, token_name: str) -> dict[str, Any]:
        try:
            payload = jwt.decode(
                token,
                self.settings.auth.jwt_secret,
                algorithms=[self.settings.auth.jwt_algorithm],
                issuer=self.settings.auth.jwt_issuer,
                options={"verify_exp": False},
            )
        except JWTError as exc:
            raise ValueError(f"{token_name} 无效") from exc

        if not isinstance(payload, dict):
            raise ValueError(f"{token_name} 载荷格式错误")
        return payload

    def _assert_request_user_matches_token_user(
        self,
        *,
        request_user: UserRead,
        actual_user: UserRead,
    ) -> None:
        if request_user.id != actual_user.id:
            raise ValueError("请求中的 user.id 与服务端记录不一致")
        if request_user.email != actual_user.email:
            raise ValueError("请求中的 user.email 与服务端记录不一致")
        if request_user.role != actual_user.role:
            raise ValueError("请求中的 user.role 与服务端记录不一致")

    def _assert_token_claims_match_user(
        self,
        *,
        token_payload: dict[str, Any],
        expected_user: UserRead,
        expected_token_type: str,
    ) -> None:
        token_type = token_payload.get("type")
        if token_type != expected_token_type:
            raise ValueError(f"令牌类型错误，期望 {expected_token_type}")

        subject = token_payload.get("sub")
        email = token_payload.get("email")
        role = token_payload.get("role")

        if subject != str(expected_user.id):
            raise ValueError("令牌中的用户标识与当前用户不一致")
        if email != expected_user.email:
            raise ValueError("令牌中的邮箱与当前用户不一致")
        if role != expected_user.role.value:
            raise ValueError("令牌中的角色与当前用户不一致")

    def _assert_refresh_token_matches_user(self, *, user: User, refresh_token: str) -> None:
        if user.last_login_at is None:
            raise ValueError("当前用户没有可用的 refresh_token 会话")

        refresh_token_hash = self.hash_token(refresh_token)
        if not user.refresh_token_hash or refresh_token_hash != user.refresh_token_hash:
            raise ValueError("refresh_token 不匹配")
        if user.refresh_token_expires_at is None or user.refresh_token_expires_at <= utc_now():
            raise ValueError("refresh_token 已过期")

    def _is_token_expired(self, token_payload: dict[str, Any]) -> bool:
        exp = self._extract_exp(token_payload)
        return exp <= int(utc_now().timestamp())

    def _assert_not_expired(self, token_payload: dict[str, Any], *, token_name: str) -> None:
        if self._is_token_expired(token_payload):
            raise ValueError(f"{token_name} 已过期")

    def _get_remaining_seconds(self, token_payload: dict[str, Any], *, token_name: str) -> int:
        exp = self._extract_exp(token_payload, token_name=token_name)
        return max(exp - int(utc_now().timestamp()), 0)

    def _extract_exp(self, token_payload: dict[str, Any], *, token_name: str = "token") -> int:
        exp = token_payload.get("exp")
        if not isinstance(exp, int):
            raise ValueError(f"{token_name} 缺少过期时间")
        return exp

    def _issue_tokens_for_user(
        self,
        *,
        user_id: UUID,
        user_email: str,
        user_role: str,
    ) -> TokenPair:
        access_token = self._create_access_token(
            user_id=user_id,
            user_email=user_email,
            user_role=user_role,
        )
        refresh_token = self._create_refresh_token(
            user_id=user_id,
            user_email=user_email,
            user_role=user_role,
        )
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            access_token_expires_in=self.settings.auth.access_token_expire_minutes * 60,
            refresh_token_expires_in=self.settings.auth.refresh_token_expire_days * 24 * 60 * 60,
        )

    def _create_access_token(self, *, user_id: UUID, user_email: str, user_role: str) -> str:
        expires_at = utc_now() + timedelta(minutes=self.settings.auth.access_token_expire_minutes)
        payload = {
            "sub": str(user_id),
            "email": user_email,
            "role": user_role,
            "type": "access",
            "iss": self.settings.auth.jwt_issuer,
            "iat": int(utc_now().timestamp()),
            "exp": int(expires_at.timestamp()),
        }
        return jwt.encode(
            payload,
            self.settings.auth.jwt_secret,
            algorithm=self.settings.auth.jwt_algorithm,
        )

    def _create_refresh_token(self, *, user_id: UUID, user_email: str, user_role: str) -> str:
        expires_at = self._refresh_token_expiry_datetime()
        payload = {
            "sub": str(user_id),
            "email": user_email,
            "role": user_role,
            "type": "refresh",
            "iss": self.settings.auth.jwt_issuer,
            "iat": int(utc_now().timestamp()),
            "exp": int(expires_at.timestamp()),
        }
        return jwt.encode(
            payload,
            self.settings.auth.jwt_secret,
            algorithm=self.settings.auth.jwt_algorithm,
        )

    def _refresh_token_expiry_datetime(self) -> datetime:
        return utc_now() + timedelta(days=self.settings.auth.refresh_token_expire_days)

    def _generate_verification_code(self) -> str:
        return f"{randbelow(1_000_000):06d}"

    async def _issue_email_code(
        self,
        *,
        email: str,
        scene: str,
    ) -> VerificationCodeSentResponse:
        now = utc_now()
        await self.repository.delete_expired_email_verification_codes(now)
        latest_verification_record = await self.repository.get_latest_email_verification_code(email)
        if latest_verification_record is not None:
            elapsed_seconds = (now - latest_verification_record.created_at).total_seconds()
            if elapsed_seconds < self.settings.mail.send_cooldown_seconds:
                raise ValueError(
                    f"同一邮箱需间隔 {self.settings.mail.send_cooldown_seconds} 秒后才能再次发送验证码"
                )
        await self.repository.delete_email_verification_codes_by_email(email)

        verification_code = self._generate_verification_code()
        expires_at = now + timedelta(seconds=self.settings.mail.verification_code_expire_seconds)
        await self.repository.create_email_verification_code(
            email=email,
            code_hash=self.hash_verification_code(verification_code),
            expires_at=expires_at,
        )
        await self.mail_sender(email, verification_code, scene)
        await self.repository.commit()

        return VerificationCodeSentResponse(
            message="验证码已发送，请查收邮箱",
            expire_seconds=self.settings.mail.verification_code_expire_seconds,
        )

    async def _consume_email_verification_code(
        self,
        *,
        email: str,
        verification_code: str,
    ) -> None:
        now = utc_now()
        await self.repository.delete_expired_email_verification_codes(now)
        verification_record = await self.repository.get_latest_email_verification_code(email)
        if verification_record is None:
            raise ValueError("请先获取邮箱验证码")
        if verification_record.expires_at <= now:
            raise ValueError("验证码已过期，请重新获取")
        if verification_record.code_hash != self.hash_verification_code(verification_code):
            raise ValueError("验证码错误")

        await self.repository.mark_email_verification_code_as_used(
            verification_code=verification_record,
            used_at=now,
        )

    async def _send_verification_email(self, receiver_email: str, verification_code: str, scene: str) -> None:
        if (
            not self.settings.mail.host
            or not self.settings.mail.username
            or not self.settings.mail.password
        ):
            raise ValueError("邮件服务配置不完整，请检查 .env 中的 MAIL 配置")

        from_address = self.settings.mail.from_address or self.settings.mail.username
        subject, plain_text_content, html_content = self._build_verification_email_content(
            verification_code=verification_code,
            scene=scene,
        )
        message = MIMEMultipart("alternative")
        message["Subject"] = Header(subject, "utf-8")
        message["From"] = formataddr((str(Header(self.settings.mail.from_name, "utf-8")), from_address))
        message["To"] = receiver_email
        message["Date"] = formatdate(localtime=True)
        message["Message-ID"] = make_msgid(domain=from_address.split("@", 1)[-1])
        if self.settings.mail.reply_to:
            message["Reply-To"] = self.settings.mail.reply_to
        message.attach(MIMEText(plain_text_content, _subtype="plain", _charset="utf-8"))
        message.attach(MIMEText(html_content, _subtype="html", _charset="utf-8"))

        try:
            client = self._create_smtp_client()
            await client.connect()
            await client.login(self.settings.mail.username, self.settings.mail.password)
            await client.sendmail(from_address, [receiver_email], message.as_string())
            await client.quit()
        except (aiosmtplib.SMTPException, OSError) as exc:
            raise ValueError(f"邮件发送失败: {exc}") from exc

    def _build_verification_email_content(
        self,
        *,
        verification_code: str,
        scene: str,
    ) -> tuple[str, str, str]:
        expire_minutes = self.settings.mail.verification_code_expire_seconds // 60
        plural = "s" if expire_minutes != 1 else ""
        base_html = """
        <div style="font-family: Arial, sans-serif; max-width: 520px; margin: 0 auto; color: #111827; background: #ffffff;">
            <div style="padding: 24px 0 12px;">
                <h1 style="margin: 0; font-size: 20px; font-weight: 600; color: #111827;">
                    IFishAgent
                </h1>
            </div>

            <div style="border: 1px solid #e5e7eb; border-radius: 8px; padding: 24px;">
                <h2 style="margin: 0 0 12px; font-size: 18px; font-weight: 600; color: #111827;">{title}</h2>
                <p style="margin: 0 0 20px; font-size: 14px; line-height: 1.6; color: #374151;">{subtitle}</p>

                <p style="margin: 0 0 8px; font-size: 14px; color: #374151;">Your verification code is:</p>
                <div style="border: 1px solid #d1d5db; border-radius: 6px; padding: 16px; text-align: center; margin-bottom: 20px; background: #f9fafb;">
                    <span style="font-size: 32px; font-weight: 700; letter-spacing: 8px; color: #111827; font-family: 'Courier New', monospace;">
                        {verification_code}
                    </span>
                </div>

                <p style="margin: 0 0 16px; font-size: 13px; line-height: 1.6; color: #4b5563;">
                    This code will expire in <strong>{expire_minutes} minute{plural}</strong>. Do not share it with anyone.
                </p>

                <p style="margin: 0; font-size: 12px; line-height: 1.6; color: #6b7280;">
                    This is an automated message. Please do not reply to this email.<br>
                    If you did not request this code, you can safely ignore this email.
                </p>
            </div>
        </div>
        """
        if scene == "reset_password":
            plain_text = (
                "Password Reset Request\n\n"
                "We received a request to reset your IFishAgent password.\n"
                f"Your verification code is: {verification_code}\n"
                f"This code will expire in {expire_minutes} minute{plural}.\n"
                "Please do not share it with anyone.\n"
                "If you did not request this code, you can safely ignore this email."
            )
            html = base_html.format(
                title="Password Reset Request",
                subtitle="We received a request to reset your IFishAgent password.",
                verification_code=verification_code,
                expire_minutes=expire_minutes,
                plural=plural,
            )
            return ("IFishAgent Password Reset Code", plain_text, html)

        plain_text = (
            "Verify Your Email\n\n"
            "Welcome! Please use the code below to complete your IFishAgent registration.\n"
            f"Your verification code is: {verification_code}\n"
            f"This code will expire in {expire_minutes} minute{plural}.\n"
            "Please do not share it with anyone.\n"
            "If you did not request this code, you can safely ignore this email."
        )
        html = base_html.format(
            title="Verify Your Email",
            subtitle="Welcome! Please use the code below to complete your IFishAgent registration.",
            verification_code=verification_code,
            expire_minutes=expire_minutes,
            plural=plural,
        )
        return ("IFishAgent Verification Code", plain_text, html)

    def _create_smtp_client(self) -> aiosmtplib.SMTP:
        port = self.settings.mail.port
        host = self.settings.mail.host
        timeout = self.settings.mail.timeout_seconds

        # 兼容常见 SMTP 端口：465 走 TLS，587 走 STARTTLS，其它端口走普通 SMTP。
        return aiosmtplib.SMTP(
            hostname=host,
            port=port,
            timeout=timeout,
            use_tls=self.settings.mail.use_ssl or port == 465,
            start_tls=True if port == 587 else False,
        )
