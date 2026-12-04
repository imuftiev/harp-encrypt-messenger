from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security.security import TokenClaims
from model.auth_session import AuthSession
from model.user import User


class AuthSessionRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, claims: TokenClaims, expires_at: datetime) -> None:
        await self.session.execute(delete(AuthSession).where(
            AuthSession.user_id == claims.user_id,
            AuthSession.expires_at <= datetime.now(timezone.utc),
        ))
        self.session.add(AuthSession(
            session_id=claims.session_id,
            user_id=claims.user_id,
            expires_at=expires_at,
        ))
        await self.session.commit()

    async def get_user(self, claims: TokenClaims) -> User | None:
        stmt = select(User).join(AuthSession, AuthSession.user_id == User.user_id).where(
            AuthSession.session_id == claims.session_id,
            AuthSession.user_id == claims.user_id,
            AuthSession.expires_at > datetime.now(timezone.utc),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def revoke(self, claims: TokenClaims) -> None:
        await self.session.execute(delete(AuthSession).where(
            AuthSession.session_id == claims.session_id,
            AuthSession.user_id == claims.user_id,
        ))
        await self.session.commit()
