from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from model.encryption import Encryption

MessageStatus = Literal["stored", "delivered", "read"]


class MessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    encrypt_type: Literal[Encryption.RSA_ENCRYPT, Encryption.KUZNYECHIK]
    receiver: str = Field(min_length=1, max_length=64)
    client_message_id: UUID
    ciphertext: str = Field(min_length=60, max_length=5464)
    key_id: str = Field(pattern=r"^[a-f0-9]{64}$")


class MessageResponse(BaseModel):
    message_id: UUID
    encrypt_type: Encryption
    created_at: datetime
    receiver: str
    status: MessageStatus


class ConversationMessage(MessageResponse):
    message: str
    direction: Literal["incoming", "outgoing"]


class HistoryPage(BaseModel):
    items: list[ConversationMessage]
    next_cursor: UUID | None


class AdminMessage(MessageResponse):
    sender: str
    message: str


class AdminMessagePage(BaseModel):
    items: list[AdminMessage]
    next_cursor: UUID | None


class ConversationSummary(BaseModel):
    username: str
    last_message_at: datetime
    unread_count: int


class ReceiptUpdate(BaseModel):
    message_ids: list[UUID] = Field(min_length=1, max_length=100)
    status: Literal["delivered", "read"]


class KuznyechikParameters(BaseModel):
    key_id: str
    key: str
    mac_key: str


class RsaParameters(BaseModel):
    key_id: str
    modulus: str
    exponent: int


class MessageCryptoParameters(BaseModel):
    sender_id: UUID
    kuznyechik: KuznyechikParameters
    rsa: RsaParameters | None
