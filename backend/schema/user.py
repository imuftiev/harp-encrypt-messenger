from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from model.role import UserRole


class RecipientResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    username: str


class UserResponse(RecipientResponse):
    email: str


class UserProfile(UserResponse):
    role: UserRole


class AdminUserResponse(UserProfile):
    user_id: UUID


class AdminRoleUpdate(BaseModel):
    role: Literal[UserRole.USER, UserRole.GUEST]


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=16, pattern=r"^[\w.-]+$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)


class UserAuthentication(BaseModel):
    login: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256)
