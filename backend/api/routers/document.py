import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from core.dependencies.dependencies import Member, get_document_service, require_admin
from model.document import ExportDocument
from model.user import User
from schema.document import DocumentPage, DocumentSummary
from service.document_service import DocumentService

router = APIRouter(tags=["documents"])
Documents = Annotated[DocumentService, Depends(get_document_service)]
Administrator = Annotated[User, Depends(require_admin)]
PageSize = Annotated[int, Query(ge=1, le=50)]


def _attachment(content: bytes, filename: str, media_type: str) -> Response:
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


def _pdf(document: ExportDocument) -> Response:
    return _attachment(document.content, document.filename, "application/pdf")


@router.post("/documents", status_code=201, response_model=DocumentSummary)
async def create_document(user: Member, service: Documents, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await service.create(user)


@router.get("/documents", response_model=DocumentPage)
async def get_documents(user: Member, service: Documents, response: Response,
                        cursor: UUID | None = None, limit: PageSize = 25):
    response.headers["Cache-Control"] = "no-store"
    return await service.page(user.user_id, limit, cursor)


@router.get("/documents/signing-certificate")
async def signing_certificate(user: Member, service: Documents):
    return _attachment(await service.certificate(), "harp-signing-cert.pem", "application/x-pem-file")


@router.get("/documents/{document_id}")
async def download_document(document_id: UUID, user: Member, service: Documents):
    return _pdf(await service.repository.download(document_id, user.user_id))


@router.get("/admin/documents", response_model=DocumentPage)
async def admin_documents(admin: Administrator, service: Documents, response: Response,
                          owner: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
                          cursor: UUID | None = None, limit: PageSize = 25):
    response.headers["Cache-Control"] = "no-store"
    return await service.admin_page(owner, limit, cursor)


@router.get("/admin/documents/{document_id}")
async def admin_download(document_id: UUID, admin: Administrator, service: Documents):
    document = await service.repository.download(document_id, None)
    logging.getLogger("uvicorn.error").info("Admin %s downloaded document %s", admin.user_id, document_id)
    return _pdf(document)
