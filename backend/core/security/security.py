from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.exception.exceptions import AuthenticationError
from core.settings.settings import get_settings

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class TokenClaims:
    user_id: UUID
    session_id: UUID


def create_jwt_token(claims: TokenClaims, issued_at: datetime, expires_at: datetime) -> str:
    settings = get_settings()
    return jwt.encode(
        {
            "sub": str(claims.user_id),
            "jti": str(claims.session_id),
            "iat": issued_at,
            "exp": expires_at,
        },
        settings.secret_key.get_secret_value(),
        algorithm=settings.access_token_encrypt_algorithm,
    )


def verify_jwt_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> TokenClaims:
    if credentials is None:
        raise AuthenticationError()
    settings = get_settings()
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.access_token_encrypt_algorithm],
            options={"require": ["sub", "jti", "iat", "exp"]},
        )
        return TokenClaims(user_id=UUID(payload["sub"]), session_id=UUID(payload["jti"]))
    except (jwt.InvalidTokenError, TypeError, ValueError) as error:
        raise AuthenticationError() from error
