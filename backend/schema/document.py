from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class DocumentSummary(BaseModel):
    document_id: UUID
    owner: str
    created_at: datetime
    message_count: int
    sha256: str


class DocumentPage(BaseModel):
    items: list[DocumentSummary]
    next_cursor: UUID | None
