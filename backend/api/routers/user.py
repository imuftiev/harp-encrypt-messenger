from typing import Annotated

from fastapi import APIRouter, Depends, Query

from core.dependencies.dependencies import CurrentUser, Member, get_user_service
from schema.user import RecipientResponse, UserCreate, UserProfile, UserResponse
from service.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"])
Users = Annotated[UserService, Depends(get_user_service)]


@router.get("/me", response_model=UserProfile)
async def get_current_user(user: CurrentUser):
    return user


@router.get("/search", response_model=RecipientResponse)
async def search_user(username: Annotated[str, Query(min_length=1, max_length=64)], user: Member, service: Users):
    return await service.find_recipient(username)


@router.post("/signup", status_code=201, response_model=UserResponse)
async def create_user(data: UserCreate, service: Users):
    return await service.create(data)
