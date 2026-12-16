from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from core.db.base import Base


class ExportDocument(Base):
    __tablename__ = "export_documents"
    __table_args__ = (
        Index("ix_export_documents_owner_created", "owner_id", "created_at", "document_id"),
        Index("ix_export_documents_created", "created_at", "document_id"),
    )

    document_id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    message_count: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)

    @property
    def filename(self) -> str:
        return f"harp-{self.document_id}.pdf"
