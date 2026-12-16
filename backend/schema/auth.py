from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AuthChallenge(BaseModel):
    step: Literal["enroll", "verify"]
    flow_token: str
    public_key: dict[str, Any]
    totp_secret: str | None = None
    totp_uri: str | None = None


class CompleteAuthentication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flow_token: str = Field(min_length=32, max_length=128)
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")
    credential: dict[str, Any]


class ResetRequest(BaseModel):
    email: EmailStr


class ResetPassword(BaseModel):
    token: str = Field(min_length=32, max_length=128)
    password: str = Field(min_length=8, max_length=256)
