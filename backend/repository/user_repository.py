from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exception.errors import UserEmailAlreadyExists, UserUsernameAlreadyExists
from model.role import UserRole
from model.user import User


class UserRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self, username: str, email: str, password_hash: str, role: UserRole = UserRole.USER,
    ) -> User:
        user = User(username=username, email=email, password_hash=password_hash, role=role)
        self.session.add(user)
        try:
            await self.session.commit()
        except IntegrityError as error:
            await self.session.rollback()
            if await self.get_by_email(email):
                raise UserEmailAlreadyExists() from error
            if await self.get_user_by_username(username):
                raise UserUsernameAlreadyExists() from error
            raise
        return user

    async def get_by_uuid(self, user_id: UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def get_all(self) -> list[User]:
        return list((await self.session.scalars(select(User).order_by(User.username))).all())

    async def get_by_login(self, login: str) -> User | None:
        if "@" in login:
            user = await self.get_by_email(login)
            if user:
                return user
        return await self.get_user_by_username(login)

    async def get_user_by_username(self, username: str) -> User | None:
        stmt = select(User).where(User.username == username)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def change_role(self, user: User, role: UserRole) -> User:
        user.role = role
        await self.session.commit()
        return user

    async def update_password_hash(self, user_id: UUID, original: str, replacement: str) -> None:
        # The login commits this update together with the new authentication session.
        stmt = update(User).where(User.user_id == user_id, User.password_hash == original)
        await self.session.execute(stmt.values(password_hash=replacement))
