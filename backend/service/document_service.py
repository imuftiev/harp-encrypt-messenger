from datetime import datetime, timezone
from hashlib import sha256
import logging
from pathlib import Path
from struct import error as StructError
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from core.documents.pdf import ReportMessage, render_report
from core.documents.signatures import PdfSigner, PdfSigningError
from core.exception.exceptions import DocumentUnavailableError
from model.document import ExportDocument
from model.encryption import Encryption
from model.user import User
from repository.document_repository import DocumentRepository
from schema.document import DocumentPage, DocumentSummary
from service.message_service import MessageService

_ALGORITHMS = {Encryption.RSA_ENCRYPT: "RSA 32768", Encryption.KUZNYECHIK: "Кузнечик"}


def _utc(time: datetime) -> datetime:
    return time.replace(tzinfo=timezone.utc) if time.tzinfo is None else time.astimezone(timezone.utc)


class DocumentService:
    def __init__(self, repository: DocumentRepository, messages: MessageService,
                 signer: PdfSigner, font_path: Path | None):
        self.repository = repository
        self.message_service = messages
        self.signer = signer
        self.font_path = font_path

    async def create(self, user: User) -> DocumentSummary:
        report_id = uuid4()
        time = datetime.now(timezone.utc)
        rows = await self.message_service.messages.export_history(user.user_id)
        messages = [
            ReportMessage(
                sender=sender, receiver=receiver,
                sent_at=_utc(message.created_at).strftime("%Y-%m-%d %H:%M:%S UTC"),
                algorithm=_ALGORITHMS[message.encrypt_type] if message.ciphertext else "Открытый текст",
                plaintext=await self.message_service.read_message(message, receiver),
                ciphertext=message.ciphertext,
            )
            for message, sender, receiver in rows
        ]
        try:
            pdf = await run_in_threadpool(render_report, user.username, str(report_id), time, messages, self.font_path)
            signed = await run_in_threadpool(self.signer.sign, pdf)
        except (OSError, StructError, ValueError, PdfSigningError) as error:
            logging.getLogger("uvicorn.error").error("Could not produce signed PDF: %s", error)
            raise DocumentUnavailableError() from error

        checksum = sha256(signed).hexdigest()
        await self.repository.create(ExportDocument(
            document_id=report_id, owner_id=user.user_id, created_at=time,
            message_count=len(messages), sha256=checksum, content=signed,
        ))
        return DocumentSummary(document_id=report_id, owner=user.username, created_at=time,
                               message_count=len(messages), sha256=checksum)

    async def page(self, owner_id: UUID | None, limit: int, cursor: UUID | None) -> DocumentPage:
        rows = await self.repository.page(owner_id, limit + 1, cursor)
        items = [
            DocumentSummary(
                document_id=row.document_id, owner=row.username, created_at=_utc(row.created_at),
                message_count=row.message_count, sha256=row.sha256,
            )
            for row in rows[:limit]
        ]
        return DocumentPage(items=items, next_cursor=items[-1].document_id if len(rows) > limit else None)

    async def admin_page(self, owner: str | None, limit: int, cursor: UUID | None) -> DocumentPage:
        owner_id = None if owner is None else (await self.message_service.get_peer(owner)).user_id
        return await self.page(owner_id, limit, cursor)

    async def certificate(self) -> bytes:
        try:
            return await run_in_threadpool(self.signer.certificate)
        except PdfSigningError as error:
            raise DocumentUnavailableError() from error
