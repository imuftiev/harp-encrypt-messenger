import logging
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from core.db.session import SessionFactory
from core.exception.exceptions import AuthenticationError
from core.security.encrypt_password import PasswordHasher
from core.security.mfa import token_hash
from core.settings.settings import get_settings
from model.auth_session import AuthSession
from model.mfa import AuthFlow, PasswordReset
from model.user import User

logger = logging.getLogger(__name__)
RESET_SECONDS = 900


def send_reset_email(address: str, token: str) -> None:
    settings = get_settings()
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = address
    message["Subject"] = "Harp: восстановление пароля"
    message.set_content(
        "Для смены пароля откройте ссылку в течение 15 минут.\n\n"
        f"{settings.public_origin}/#reset={token}\n\n"
        "Если вы не запрашивали смену пароля, проигнорируйте письмо."
    )
    context = ssl.create_default_context()
    try:
        if settings.smtp_ssl:
            connection = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=context)
        else:
            connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        with connection:
            if not settings.smtp_ssl:
                connection.starttls(context=context)
            if settings.smtp_username and settings.smtp_password:
                connection.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            connection.send_message(message)
    except (OSError, smtplib.SMTPException):
        # Never log the address or the reset token.
        logger.error("Password reset email delivery failed")


class PasswordResetService:
    def __init__(self, session: AsyncSession, password_hash: PasswordHasher):
        self.session = session
        self.password_hash = password_hash

    async def prepare(self, email: str) -> tuple[str, str] | None:
        statement = select(User).where(User.email == email).with_for_update()
        user = (await self.session.scalars(statement)).one_or_none()
        if user is None:
            return None
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        await self.session.execute(delete(PasswordReset).where(PasswordReset.expires <= now))
        await self.session.execute(delete(PasswordReset).where(PasswordReset.user_id == user.user_id))
        self.session.add(PasswordReset(token_hash=token_hash(token), user_id=user.user_id, expires=now + RESET_SECONDS))
        await self.session.commit()
        return user.email, token

    async def reset(self, token: str, password: str) -> None:
        digest = token_hash(token)
        reset = await self.session.get(PasswordReset, digest)
        if reset is None:
            raise AuthenticationError("Ссылка недействительна или устарела.")
        statement = select(User).where(User.user_id == reset.user_id).with_for_update()
        user = (await self.session.scalars(statement)).one_or_none()
        reset = await self.session.get(PasswordReset, digest, populate_existing=True)
        if user is None or reset is None or reset.expires <= int(time.time()):
            raise AuthenticationError("Ссылка недействительна или устарела.")
        user.password_hash = await run_in_threadpool(self.password_hash.hash, password)
        await self.session.execute(delete(PasswordReset).where(PasswordReset.user_id == user.user_id))
        await self.session.execute(delete(AuthFlow).where(AuthFlow.user_id == user.user_id))
        await self.session.execute(delete(AuthSession).where(AuthSession.user_id == user.user_id))
        await self.session.commit()


async def deliver_password_reset(email: str) -> None:
    try:
        async with SessionFactory() as session:
            delivery = await PasswordResetService(session, PasswordHasher()).prepare(email)
        if delivery:
            await run_in_threadpool(send_reset_email, *delivery)
    except Exception:
        # Keep account existence and reset tokens out of responses and logs.
        logger.error("Password reset request could not be processed")

