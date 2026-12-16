from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from core.security.encrypt_password import PasswordHasher
from core.security.encryption.messages import MessageCrypto
from core.settings.settings import get_settings
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.session import get_session
from core.documents.signatures import PdfSigner
from core.exception.exceptions import AuthenticationError, ForbiddenError
from core.security.security import TokenClaims, verify_jwt_token
from model.role import UserRole
from model.user import User
from repository.auth_session_repository import AuthSessionRepository
from repository.document_repository import DocumentRepository
from repository.message_repository import MessageRepository
from repository.user_repository import UserRepository
from service.auth_service import AuthenticationService
from service.document_service import DocumentService
from service.message_service import MessageService
from service.user_service import UserService

Database = Annotated[AsyncSession, Depends(get_session)]
Claims = Annotated[TokenClaims, Depends(verify_jwt_token)]


@lru_cache
def get_password_hash() -> PasswordHasher:
    return PasswordHasher()


@lru_cache
def get_message_crypto() -> MessageCrypto:
    return MessageCrypto(get_settings().crypto_key_dir)


def get_user_repository(session: Database) -> UserRepository:
    return UserRepository(session)


def get_auth_repository(session: Database) -> AuthSessionRepository:
    return AuthSessionRepository(session)


Users = Annotated[UserRepository, Depends(get_user_repository)]
AuthSessions = Annotated[AuthSessionRepository, Depends(get_auth_repository)]


def get_user_service(users: Users) -> UserService:
    return UserService(users, get_password_hash())


def get_auth_service(session: Database, users: Users) -> AuthenticationService:
    return AuthenticationService(session, users, get_password_hash())


def get_message_service(session: Database, users: Users) -> MessageService:
    return MessageService(MessageRepository(session), users, get_message_crypto())


def get_document_service(session: Database, messages: Annotated[MessageService, Depends(get_message_service)]) -> DocumentService:
    settings = get_settings()
    signer = PdfSigner(settings.pdf_signing_dir or settings.crypto_key_dir)
    return DocumentService(DocumentRepository(session), messages, signer, settings.pdf_font_path)


async def get_current_user(claims: Claims, sessions: AuthSessions) -> User:
    user = await sessions.get_user(claims)
    if user is None:
        raise AuthenticationError()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_member(user: CurrentUser) -> User:
    if user.role not in (UserRole.USER, UserRole.ADMIN):
        raise ForbiddenError()
    return user


async def require_admin(user: CurrentUser) -> User:
    if user.role != UserRole.ADMIN:
        raise ForbiddenError()
    return user


Member = Annotated[User, Depends(require_member)]
