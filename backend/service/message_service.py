from datetime import timezone
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from core.exception.errors import UserNotFound
from core.exception.exceptions import ConflictError, InvalidMessageError, KeyUnavailableError
from core.security.encryption.messages import MessageCrypto
from model.encryption import Encryption
from model.message import Message, utc_now
from model.role import UserRole
from model.user import User
from repository.message_repository import MessageRepository
from repository.user_repository import UserRepository
from schema.message import (
    AdminMessage,
    AdminMessagePage,
    ConversationMessage,
    ConversationSummary,
    HistoryPage,
    MessageCreateRequest,
    MessageResponse,
    MessageStatus,
)


def message_status(message: Message) -> MessageStatus:
    if message.read_at:
        return "read"
    if message.delivered_at:
        return "delivered"
    return "stored"


def message_response(message: Message, receiver: str) -> MessageResponse:
    return MessageResponse(
        message_id=message.message_id,
        encrypt_type=Encryption.PLAIN if message.ciphertext is None else message.encrypt_type,
        created_at=message.created_at.replace(tzinfo=timezone.utc),
        receiver=receiver,
        status=message_status(message),
    )


def ensure_same_message(message: Message, request: MessageCreateRequest, receiver_id: UUID) -> None:
    if (
        message.receiver_id != receiver_id or message.ciphertext != request.ciphertext
        or message.crypto_key_id != request.key_id or message.encrypt_type != request.encrypt_type
    ):
        raise ConflictError("This client message ID belongs to another message")


class MessageService:
    def __init__(self, messages: MessageRepository, users: UserRepository, crypto: MessageCrypto):
        self.messages = messages
        self.users = users
        self.crypto = crypto

    async def get_peer(self, username: str) -> User:
        user = await self.users.get_user_by_username(username)
        if user is None:
            raise UserNotFound()
        return user

    async def create(self, request: MessageCreateRequest, sender_id: UUID) -> MessageResponse:
        recipient = await self.get_peer(request.receiver)
        receiver_id, username = recipient.user_id, recipient.username
        client_id = request.client_message_id
        existing = await self.messages.get_by_client_id(sender_id, client_id)
        if existing is not None:
            ensure_same_message(existing, request, receiver_id)
            return message_response(existing, username)
        if recipient.role == UserRole.GUEST:
            raise UserNotFound()

        await run_in_threadpool(
            self.crypto.decode, request.encrypt_type, request.key_id, request.ciphertext,
            sender_id, username, client_id,
        )
        self_read = utc_now() if sender_id == receiver_id else None
        message = Message(
            sender_id=sender_id,
            receiver_id=receiver_id,
            client_message_id=client_id,
            ciphertext=request.ciphertext,
            crypto_key_id=request.key_id,
            encrypt_type=request.encrypt_type,
            delivered_at=self_read,
            read_at=self_read,
        )
        try:
            stored = await self.messages.create(message)
        except IntegrityError:
            stored = await self.messages.get_by_client_id(sender_id, client_id)
            if stored is None:
                raise
            ensure_same_message(stored, request, receiver_id)
        return message_response(stored, username)

    async def read_message(self, message: Message, receiver: str) -> str:
        if message.message is not None:
            return message.message
        if message.ciphertext is None or message.crypto_key_id is None or message.client_message_id is None:
            raise KeyUnavailableError("Stored message is incomplete")
        try:
            return await run_in_threadpool(
                self.crypto.decode, message.encrypt_type, message.crypto_key_id, message.ciphertext,
                message.sender_id, receiver, message.client_message_id,
            )
        except InvalidMessageError as error:
            raise KeyUnavailableError("Stored message failed validation") from error

    async def history(self, user: User, username: str, limit: int, cursor: UUID | None) -> HistoryPage:
        peer = await self.get_peer(username)
        messages = await self.messages.history(user.user_id, peer.user_id, limit + 1, cursor)
        items = []
        for message in messages[:limit]:
            outgoing = message.sender_id == user.user_id
            receiver = peer.username if outgoing else user.username
            items.append(ConversationMessage(
                **message_response(message, receiver).model_dump(),
                message=await self.read_message(message, receiver),
                direction="outgoing" if outgoing else "incoming",
            ))
        return HistoryPage(
            items=items,
            next_cursor=items[-1].message_id if len(messages) > limit else None,
        )

    async def admin_history(self, sender: str | None, limit: int, cursor: UUID | None) -> AdminMessagePage:
        user_id = None if sender is None else (await self.get_peer(sender)).user_id
        rows = await self.messages.admin_history(user_id, limit + 1, cursor)
        items = [
            AdminMessage(
                **message_response(message, receiver_name).model_dump(),
                sender=sender_name,
                message=await self.read_message(message, receiver_name),
            )
            for message, sender_name, receiver_name in rows[:limit]
        ]
        return AdminMessagePage(items=items, next_cursor=items[-1].message_id if len(rows) > limit else None)

    async def conversations(self, user_id: UUID, limit: int) -> list[ConversationSummary]:
        rows = await self.messages.get_conversations(user_id, limit)
        return [
            ConversationSummary(
                username=row.username,
                last_message_at=row.last_message_at.replace(tzinfo=timezone.utc),
                unread_count=row.unread_count,
            )
            for row in rows
        ]
