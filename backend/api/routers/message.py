from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from starlette.concurrency import run_in_threadpool

from core.dependencies.dependencies import Database, Member, get_message_crypto, get_message_service
from repository.message_repository import MessageRepository
from schema.message import (
    ConversationSummary,
    HistoryPage,
    MessageCreateRequest,
    MessageCryptoParameters,
    MessageResponse,
    ReceiptUpdate,
)
from service.message_service import MessageService

router = APIRouter(prefix="/messages", tags=["messages"])
Messages = Annotated[MessageService, Depends(get_message_service)]


@router.get("/crypto/parameters", response_model=MessageCryptoParameters)
async def crypto_parameters(user: Member, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await run_in_threadpool(get_message_crypto().parameters, user.user_id)


@router.post("/", status_code=201, response_model=MessageResponse)
async def create_message(data: MessageCreateRequest, user: Member, service: Messages):
    return await service.create(data, user.user_id)


@router.get("/", response_model=HistoryPage)
async def get_messages(
    username: Annotated[str, Query(min_length=1, max_length=64)],
    user: Member,
    service: Messages,
    response: Response,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
):
    response.headers["Cache-Control"] = "no-store"
    return await service.history(user, username, limit, cursor)


@router.get("/conversations", response_model=list[ConversationSummary])
async def get_conversations(
    user: Member, service: Messages, limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    return await service.conversations(user.user_id, limit)


@router.post("/receipts/", status_code=204)
async def update_receipts(data: ReceiptUpdate, user: Member, session: Database) -> None:
    await MessageRepository(session).update_receipts(user.user_id, data)
