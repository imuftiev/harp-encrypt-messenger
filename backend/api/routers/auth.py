from typing import Annotated

from fastapi import APIRouter, Depends

from core.dependencies.dependencies import AuthSessions, Claims, get_auth_service
from schema.token import Token
from schema.user import UserAuthentication
from service.auth_service import AuthenticationService

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login/", response_model=Token)
async def login(data: UserAuthentication, service: Annotated[AuthenticationService, Depends(get_auth_service)]):
    return await service.login(data)


@router.post("/logout/", status_code=204)
async def logout(claims: Claims, sessions: AuthSessions) -> None:
    await sessions.revoke(claims)
