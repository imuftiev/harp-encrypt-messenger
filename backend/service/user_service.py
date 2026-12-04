from uuid import UUID

from core.security.encrypt_password import PasswordHasher
from starlette.concurrency import run_in_threadpool

from core.exception.errors import UserNotFound
from core.exception.exceptions import ForbiddenError
from model.role import UserRole
from model.user import User
from repository.user_repository import UserRepository
from schema.user import UserCreate


class UserService:
    def __init__(self, repository: UserRepository, password_hash: PasswordHasher):
        self.repository = repository
        self.password_hash = password_hash

    async def create(self, data: UserCreate, role: UserRole = UserRole.USER) -> User:
        hashed = await run_in_threadpool(self.password_hash.hash, data.password)
        return await self.repository.create(data.username, str(data.email), hashed, role)

    async def find_recipient(self, username: str) -> User:
        user = await self.repository.get_user_by_username(username)
        if user is None or user.role == UserRole.GUEST:
            raise UserNotFound()
        return user

    async def get_all(self) -> list[User]:
        return await self.repository.get_all()

    async def change_role(self, user_id: UUID, role: UserRole) -> User:
        user = await self.repository.get_by_uuid(user_id)
        if user is None:
            raise UserNotFound()
        if user.role == UserRole.ADMIN:
            raise ForbiddenError("Administrator accounts are managed outside the web interface")
        return await self.repository.change_role(user, role)
