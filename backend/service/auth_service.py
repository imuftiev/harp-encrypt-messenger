from datetime import datetime, timedelta, timezone
from uuid import uuid4

from core.security.encrypt_password import PasswordHasher
from starlette.concurrency import run_in_threadpool

from core.exception.exceptions import InvalidCredentialsError
from core.security.security import TokenClaims, create_jwt_token
from core.settings.settings import get_settings
from repository.auth_session_repository import AuthSessionRepository
from repository.user_repository import UserRepository
from schema.token import Token
from schema.user import UserAuthentication


class AuthenticationService:
    def __init__(
        self, users: UserRepository, sessions: AuthSessionRepository, password_hash: PasswordHasher,
    ):
        self.users = users
        self.sessions = sessions
        self.password_hash = password_hash

    async def login(self, data: UserAuthentication) -> Token:
        user = await self.users.get_by_login(data.login)
        if user is None or not await run_in_threadpool(
            self.password_hash.verify, data.password, user.password_hash,
        ):
            raise InvalidCredentialsError()

        if self.password_hash.needs_upgrade(user.password_hash):
            hashed = await run_in_threadpool(self.password_hash.hash, data.password)
            await self.users.update_password_hash(user.user_id, user.password_hash, hashed)
        claims = TokenClaims(user_id=user.user_id, session_id=uuid4())
        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=get_settings().access_token_expires_minutes)
        await self.sessions.create(claims, expires)
        return Token(access_token=create_jwt_token(claims, now, expires), token_type="Bearer")
