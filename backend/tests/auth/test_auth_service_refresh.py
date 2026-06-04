from __future__ import annotations

import sys
import unittest
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from jose import jwt

current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))

from auth.models import EmailVerificationCode, User, UserRole
from auth.schemas import (
    RefreshAccessTokenRequest,
    RegisterUserRequest,
    ResetPasswordRequest,
    SendRegisterCodeRequest,
    SendResetPasswordCodeRequest,
    UserRead,
)
from auth.service import AuthService, utc_now
from core.config import AuthSettings, MailSettings, Settings


class FakeAuthRepository:
    def __init__(self, user: User | None) -> None:
        self.user = user
        self.verification_code: EmailVerificationCode | None = None
        self.deleted_expired_called = False
        self.deleted_by_email: str | None = None
        self.committed = False

    async def get_user_by_id(self, user_id):
        if self.user is None or self.user.id != user_id:
            return None
        return self.user

    async def get_user_by_email(self, email: str):
        if self.user is None or self.user.email != email:
            return None
        return self.user

    async def delete_expired_email_verification_codes(self, now):
        self.deleted_expired_called = True
        if self.verification_code is not None and self.verification_code.expires_at <= now:
            self.verification_code = None
        return 1

    async def delete_email_verification_codes_by_email(self, email: str):
        self.deleted_by_email = email
        if self.verification_code is not None and self.verification_code.email == email:
            self.verification_code = None
        return 1

    async def create_email_verification_code(self, *, email: str, code_hash: str, expires_at):
        self.verification_code = EmailVerificationCode(
            id=uuid4(),
            email=email,
            code_hash=code_hash,
            expires_at=expires_at,
            used_at=None,
            created_at=utc_now(),
        )
        return self.verification_code

    async def get_latest_email_verification_code(self, email: str):
        if self.verification_code is None or self.verification_code.email != email:
            return None
        return self.verification_code

    async def mark_email_verification_code_as_used(self, *, verification_code: EmailVerificationCode, used_at):
        verification_code.used_at = used_at
        return verification_code

    async def create_user(self, *, email: str, password_hash: str, role=UserRole.USER, is_verified: bool = False):
        now = utc_now()
        self.user = User(
            id=uuid4(),
            email=email,
            password_hash=password_hash,
            role=role,
            is_verified=is_verified,
            created_at=now,
            updated_at=now,
        )
        return self.user

    async def save_refresh_token(self, *, user: User, refresh_token_hash: str, refresh_token_expires_at, last_login_at):
        user.refresh_token_hash = refresh_token_hash
        user.refresh_token_expires_at = refresh_token_expires_at
        user.last_login_at = last_login_at
        return user

    async def update_password_hash(self, *, user: User, password_hash: str):
        user.password_hash = password_hash
        return user

    async def clear_refresh_token(self, *, user: User):
        user.refresh_token_hash = None
        user.refresh_token_expires_at = None
        return user

    async def commit(self):
        self.committed = True


def make_settings() -> Settings:
    return Settings(
        auth=AuthSettings(
            jwt_secret="test-secret",
            jwt_algorithm="HS256",
            access_token_expire_minutes=60,
            refresh_token_expire_days=30,
            jwt_issuer="test-issuer",
        ),
        mail=MailSettings(
            host="smtpdm.aliyun.com",
            port=80,
            username="sender@example.com",
            password="smtp-password",
            from_address="sender@example.com",
            from_name="PerfectAgent",
            send_cooldown_seconds=120,
            verification_code_expire_seconds=300,
        ),
    )


def make_user() -> User:
    now = utc_now()
    return User(
        id=uuid4(),
        email="user@example.com",
        password_hash="hashed-password",
        role=UserRole.USER,
        is_verified=True,
        last_login_at=now,
        refresh_token_expires_at=now + timedelta(days=30),
        created_at=now,
        updated_at=now,
    )


def build_expired_access_token(*, service: AuthService, user: User) -> str:
    issued_at = utc_now() - timedelta(minutes=10)
    expires_at = utc_now() - timedelta(minutes=1)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role.value,
        "type": "access",
        "iss": service.settings.auth.jwt_issuer,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(
        payload,
        service.settings.auth.jwt_secret,
        algorithm=service.settings.auth.jwt_algorithm,
    )


class RefreshAccessTokenServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_original_access_token_when_not_expired(self) -> None:
        settings = make_settings()
        user = make_user()
        service = AuthService(repository=FakeAuthRepository(user), settings=settings)

        access_token = service._create_access_token(
            user_id=user.id,
            user_email=user.email,
            user_role=user.role.value,
        )
        refresh_token = service._create_refresh_token(
            user_id=user.id,
            user_email=user.email,
            user_role=user.role.value,
        )
        user.refresh_token_hash = service.hash_token(refresh_token)

        payload = RefreshAccessTokenRequest(
            user=UserRead.model_validate(user),
            access_token=access_token,
            refresh_token=refresh_token,
        )

        response = await service.refresh_access_token(payload)

        self.assertEqual(response.user.id, user.id)
        self.assertEqual(response.tokens.access_token, access_token)
        self.assertEqual(response.tokens.refresh_token, refresh_token)
        self.assertGreater(response.tokens.access_token_expires_in, 0)
        self.assertGreater(response.tokens.refresh_token_expires_in, 0)

    async def test_returns_new_access_token_when_original_access_token_is_expired(self) -> None:
        settings = make_settings()
        user = make_user()
        service = AuthService(repository=FakeAuthRepository(user), settings=settings)

        expired_access_token = build_expired_access_token(service=service, user=user)
        refresh_token = service._create_refresh_token(
            user_id=user.id,
            user_email=user.email,
            user_role=user.role.value,
        )
        user.refresh_token_hash = service.hash_token(refresh_token)

        payload = RefreshAccessTokenRequest(
            user=UserRead.model_validate(user),
            access_token=expired_access_token,
            refresh_token=refresh_token,
        )

        response = await service.refresh_access_token(payload)

        self.assertNotEqual(response.tokens.access_token, expired_access_token)
        self.assertEqual(response.tokens.refresh_token, refresh_token)
        decoded_payload = service._decode_token(
            response.tokens.access_token,
            token_name="access_token",
        )
        self.assertEqual(decoded_payload["type"], "access")
        self.assertEqual(decoded_payload["sub"], str(user.id))
        self.assertGreater(response.tokens.access_token_expires_in, 0)

    async def test_raises_when_refresh_token_does_not_match_stored_session(self) -> None:
        settings = make_settings()
        user = make_user()
        service = AuthService(repository=FakeAuthRepository(user), settings=settings)

        access_token = service._create_access_token(
            user_id=user.id,
            user_email=user.email,
            user_role=user.role.value,
        )
        refresh_token = service._create_refresh_token(
            user_id=user.id,
            user_email=user.email,
            user_role=user.role.value,
        )
        user.refresh_token_hash = service.hash_token("another-refresh-token")

        payload = RefreshAccessTokenRequest(
            user=UserRead.model_validate(user),
            access_token=access_token,
            refresh_token=refresh_token,
        )

        with self.assertRaisesRegex(ValueError, "refresh_token 不匹配"):
            await service.refresh_access_token(payload)

    async def test_send_register_code_creates_verification_record(self) -> None:
        settings = make_settings()
        repository = FakeAuthRepository(None)
        sent_messages: list[tuple[str, str, str]] = []

        async def fake_mail_sender(email: str, code: str, scene: str) -> None:
            sent_messages.append((email, code, scene))

        service = AuthService(
            repository=repository,
            settings=settings,
            mail_sender=fake_mail_sender,
        )

        response = await service.send_register_code(
            SendRegisterCodeRequest(email="new_user@example.com")
        )

        self.assertEqual(response.expire_seconds, 300)
        self.assertEqual(response.message, "验证码已发送，请查收邮箱")
        self.assertIsNotNone(repository.verification_code)
        self.assertEqual(repository.verification_code.email, "new_user@example.com")
        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(sent_messages[0][0], "new_user@example.com")
        self.assertEqual(len(sent_messages[0][1]), 6)
        self.assertTrue(sent_messages[0][1].isdigit())
        self.assertEqual(sent_messages[0][2], "register")
        self.assertTrue(repository.committed)

    async def test_send_register_code_rejects_resend_within_120_seconds(self) -> None:
        settings = make_settings()
        repository = FakeAuthRepository(None)

        async def fake_mail_sender(_email: str, _code: str, _scene: str) -> None:
            return None

        service = AuthService(
            repository=repository,
            settings=settings,
            mail_sender=fake_mail_sender,
        )
        repository.verification_code = EmailVerificationCode(
            id=uuid4(),
            email="new_user@example.com",
            code_hash=service.hash_verification_code("123456"),
            expires_at=utc_now() + timedelta(minutes=5),
            used_at=None,
            created_at=utc_now() - timedelta(seconds=30),
        )

        with self.assertRaisesRegex(ValueError, "同一邮箱需间隔 120 秒后才能再次发送验证码"):
            await service.send_register_code(
                SendRegisterCodeRequest(email="new_user@example.com")
            )

    async def test_register_user_requires_valid_verification_code(self) -> None:
        settings = make_settings()
        repository = FakeAuthRepository(None)

        async def fake_mail_sender(_email: str, _code: str, _scene: str) -> None:
            return None

        service = AuthService(
            repository=repository,
            settings=settings,
            mail_sender=fake_mail_sender,
        )
        verification_code = "123456"
        repository.verification_code = EmailVerificationCode(
            id=uuid4(),
            email="new_user@example.com",
            code_hash=service.hash_verification_code(verification_code),
            expires_at=utc_now() + timedelta(minutes=5),
            used_at=None,
            created_at=utc_now(),
        )

        response = await service.register_user(
            RegisterUserRequest(
                email="new_user@example.com",
                password="Password1",
                verification_code=verification_code,
            )
        )

        self.assertEqual(response.user.email, "new_user@example.com")
        self.assertTrue(response.user.is_verified)
        self.assertIsNotNone(repository.verification_code)
        self.assertIsNotNone(repository.verification_code.used_at)
        self.assertTrue(repository.committed)

    async def test_send_reset_password_code_requires_existing_user(self) -> None:
        settings = make_settings()
        user = make_user()
        repository = FakeAuthRepository(user)
        sent_messages: list[tuple[str, str, str]] = []

        async def fake_mail_sender(email: str, code: str, scene: str) -> None:
            sent_messages.append((email, code, scene))

        service = AuthService(
            repository=repository,
            settings=settings,
            mail_sender=fake_mail_sender,
        )

        response = await service.send_reset_password_code(
            SendResetPasswordCodeRequest(email=user.email)
        )

        self.assertEqual(response.message, "验证码已发送，请查收邮箱")
        self.assertIsNotNone(repository.verification_code)
        self.assertEqual(repository.verification_code.email, user.email)
        self.assertEqual(sent_messages[0][2], "reset_password")

    async def test_reset_password_updates_password_and_clears_refresh_token(self) -> None:
        settings = make_settings()
        user = make_user()
        user.refresh_token_hash = "old-refresh-token-hash"
        repository = FakeAuthRepository(user)

        async def fake_mail_sender(_email: str, _code: str, _scene: str) -> None:
            return None

        service = AuthService(
            repository=repository,
            settings=settings,
            mail_sender=fake_mail_sender,
        )
        verification_code = "654321"
        repository.verification_code = EmailVerificationCode(
            id=uuid4(),
            email=user.email,
            code_hash=service.hash_verification_code(verification_code),
            expires_at=utc_now() + timedelta(minutes=5),
            used_at=None,
            created_at=utc_now(),
        )

        response = await service.reset_password(
            ResetPasswordRequest(
                email=user.email,
                verification_code=verification_code,
                new_password="NewPassword1",
            )
        )

        self.assertEqual(response.message, "密码重置成功，请重新登录")
        self.assertTrue(service.verify_password("NewPassword1", user.password_hash))
        self.assertIsNone(user.refresh_token_hash)
        self.assertIsNone(user.refresh_token_expires_at)
        self.assertIsNotNone(repository.verification_code)
        self.assertIsNotNone(repository.verification_code.used_at)
        self.assertTrue(repository.committed)


if __name__ == "__main__":
    unittest.main()
