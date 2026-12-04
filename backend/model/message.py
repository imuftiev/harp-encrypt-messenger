import datetime
import uuid
from model.encryption import Encryption
from sqlalchemy import Enum as SAEnum
from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from core.db.base import Base


def utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "(message IS NOT NULL AND ciphertext IS NULL AND crypto_key_id IS NULL) OR "
            "(message IS NULL AND ciphertext IS NOT NULL AND crypto_key_id IS NOT NULL AND client_message_id IS NOT NULL)",
            name="ck_messages_payload",
        ),
        UniqueConstraint("sender_id", "client_message_id", name="uq_messages_sender_client_id"),
        Index("ix_messages_sender_receiver_created", "sender_id", "receiver_id", "created_at", "message_id"),
        Index("ix_messages_receiver_created", "receiver_id", "created_at", "message_id"),
    )

    message_id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4
    )
    message: Mapped[str | None] = mapped_column(String(255))
    ciphertext: Mapped[str | None] = mapped_column(Text)
    crypto_key_id: Mapped[str | None] = mapped_column(String(64))
    encrypt_type: Mapped["Encryption"] = mapped_column(
        SAEnum(
            Encryption,
            name="encrypt_type",
            native_enum=False,
            create_constraint=True
        ),
        nullable=False,
        default=Encryption.PLAIN
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        nullable=False,
        default=utc_now
    )

    client_message_id: Mapped[uuid.UUID | None]
    delivered_at: Mapped[datetime.datetime | None]
    read_at: Mapped[datetime.datetime | None]

    sender_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.user_id"),
        nullable=False
    )

    receiver_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.user_id"),
        nullable=False
    )

    sender: Mapped["User"] = relationship(
        back_populates="sent_messages",
        foreign_keys=[sender_id]
    )
    receiver: Mapped["User"] = relationship(
        back_populates="received_messages",
        foreign_keys=[receiver_id]
    )
