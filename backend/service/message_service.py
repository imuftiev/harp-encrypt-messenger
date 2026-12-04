from uuid import UUID
from repository.message_repository import MessageRepository
from repository.user_repository import UserRepository
from schema.message import MessageCreateRequest, MessageCreateData, MessageResponse


class MessageService:
    def __init__(self, message_repository: MessageRepository, user_repository: UserRepository):
        self.message_repository = message_repository
        self.user_repository = user_repository

    async def create(self, message_create: MessageCreateRequest, sender_id: UUID) -> MessageResponse:
        message_create = MessageCreateData(
            **message_create.model_dump(),
            sender_id=sender_id,
            receiver_id= await self.user_repository.get_user_uuid_by_username(message_create.receiver)
        )
        message = await self.message_repository.create(message_create)
        message_response = MessageResponse(
            message_id=message.message_id,
            sender_id=message.sender_id,
            encrypt_type=message.encrypt_type,
            created_at=message.created_at
        )
        return message_response
