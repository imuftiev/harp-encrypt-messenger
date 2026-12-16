from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exception.exceptions import NotFoundError
from model.document import ExportDocument
from model.user import User


class DocumentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, document: ExportDocument) -> None:
        self.session.add(document)
        await self.session.commit()

    async def download(self, document_id: UUID, owner_id: UUID | None) -> ExportDocument:
        stmt = select(ExportDocument).where(ExportDocument.document_id == document_id)
        if owner_id is not None:
            stmt = stmt.where(ExportDocument.owner_id == owner_id)
        document = (await self.session.execute(stmt)).scalar_one_or_none()
        if document is None:
            raise NotFoundError("Document not found")
        return document

    async def page(self, owner_id: UUID | None, limit: int, cursor: UUID | None):
        stmt = select(
            ExportDocument.document_id, User.username, ExportDocument.created_at,
            ExportDocument.message_count, ExportDocument.sha256,
        ).join(User, User.user_id == ExportDocument.owner_id)
        if owner_id is not None:
            stmt = stmt.where(ExportDocument.owner_id == owner_id)
        if cursor is not None:
            boundary = select(ExportDocument.created_at).where(ExportDocument.document_id == cursor)
            if owner_id is not None:
                boundary = boundary.where(ExportDocument.owner_id == owner_id)
            before = (await self.session.execute(boundary)).scalar_one_or_none()
            if before is None:
                raise NotFoundError("Document cursor not found")
            stmt = stmt.where(or_(
                ExportDocument.created_at < before,
                and_(ExportDocument.created_at == before, ExportDocument.document_id < cursor),
            ))
        stmt = stmt.order_by(ExportDocument.created_at.desc(), ExportDocument.document_id.desc()).limit(limit)
        return (await self.session.execute(stmt)).all()
