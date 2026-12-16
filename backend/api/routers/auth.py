from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from core.dependencies.dependencies import AuthSessions, Claims, Database, get_auth_service, get_password_hash
from core.security.rate_limit import limit_attempts
from core.settings.settings import get_settings
from schema.auth import AuthChallenge, CompleteAuthentication, ResetPassword, ResetRequest
from schema.token import Token
from schema.user import UserAuthentication
from service.auth_service import AuthenticationService
from service.password_reset_service import PasswordResetService, deliver_password_reset

router = APIRouter(prefix="/auth", tags=["authentication"])
Auth = Annotated[AuthenticationService, Depends(get_auth_service)]


@router.post("/login/", response_model=AuthChallenge)
async def login(data: UserAuthentication, service: Auth, session: Database, request: Request):
    await limit_attempts(session, request, "login", 30)
    await limit_attempts(session, request, "login-account", 15, subject=data.login.casefold())
    return await service.login(data)


@router.post("/complete", response_model=Token)
async def complete(data: CompleteAuthentication, service: Auth, session: Database, request: Request):
    await limit_attempts(session, request, "complete", 60)
    return await service.complete(data)


@router.post("/password/forgot", status_code=202)
async def forgot(data: ResetRequest, session: Database, request: Request, background: BackgroundTasks):
    await limit_attempts(session, request, "forgot", 10)
    settings = get_settings()
    if not settings.smtp_host or not settings.smtp_from:
        raise HTTPException(503, "Отправка писем не настроена.")
    try:
        await limit_attempts(session, request, "forgot-email", 3, subject=str(data.email).casefold())
    except HTTPException as error:
        if error.status_code != 429:
            raise
        return {"message": "Если аккаунт существует, на почту отправлена ссылка."}
    background.add_task(deliver_password_reset, str(data.email))
    return {"message": "Если аккаунт существует, на почту отправлена ссылка."}


@router.post("/password/reset", status_code=204)
async def reset(data: ResetPassword, session: Database, request: Request) -> None:
    await limit_attempts(session, request, "reset", 30)
    await PasswordResetService(session, get_password_hash()).reset(data.token, data.password)


@router.post("/logout/", status_code=204)
async def logout(claims: Claims, sessions: AuthSessions) -> None:
    await sessions.revoke(claims)
