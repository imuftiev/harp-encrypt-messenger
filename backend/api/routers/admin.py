import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from core.dependencies.dependencies import get_message_service, get_user_service, require_admin
from model.user import User
from schema.message import AdminMessagePage
from service.message_service import MessageService
from schema.user import AdminRoleUpdate, AdminUserResponse
from service.user_service import UserService

router = APIRouter(prefix="/admin", tags=["administration"], dependencies=[Depends(require_admin)])
Users = Annotated[UserService, Depends(get_user_service)]


@router.get("/users/all", response_model=list[AdminUserResponse])
async def get_all_users(service: Users):
    return await service.get_all()


@router.patch("/users/{user_id}/role", response_model=AdminUserResponse)
async def change_user_role(user_id: UUID, data: AdminRoleUpdate, service: Users):
    return await service.change_role(user_id, data.role)


@router.get("/messages", response_model=AdminMessagePage)
async def read_messages(
    admin: Annotated[User, Depends(require_admin)],
    service: Annotated[MessageService, Depends(get_message_service)],
    response: Response,
    sender: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
):
    response.headers["Cache-Control"] = "no-store"
    page = await service.admin_history(sender, limit, cursor)
    logging.getLogger("uvicorn.error").info("Admin %s read %d message records", admin.user_id, len(page.items))
    return page
