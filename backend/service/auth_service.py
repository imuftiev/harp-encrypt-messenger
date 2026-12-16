import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode
from uuid import uuid4

from cryptography.fernet import InvalidToken
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from webauthn import (
    generate_authentication_options, generate_registration_options, options_to_json,
    verify_authentication_response, verify_registration_response,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, UserVerificationRequirement,
)

from core.exception.exceptions import InvalidCredentialsError
from core.security.encrypt_password import PasswordHasher
from core.security.mfa import new_totp_secret, secret_cipher, token_hash, verify_totp
from core.security.security import TokenClaims, create_jwt_token
from core.settings.settings import get_settings
from model.auth_session import AuthSession
from model.mfa import AuthFlow, MfaFactor
from model.user import User
from repository.user_repository import UserRepository
from schema.auth import AuthChallenge, CompleteAuthentication
from schema.token import Token
from schema.user import UserAuthentication

FLOW_SECONDS = 300
MAX_ATTEMPTS = 5


class AuthenticationService:
    def __init__(self, session: AsyncSession, users: UserRepository, password_hash: PasswordHasher):
        self.session = session
        self.users = users
        self.password_hash = password_hash

    async def lock_user(self, user_id) -> User | None:
        statement = select(User).where(User.user_id == user_id).with_for_update().execution_options(populate_existing=True)
        return (await self.session.scalars(statement)).one_or_none()

    async def login(self, data: UserAuthentication) -> AuthChallenge:
        user = await self.users.get_by_login(data.login)
        if user is None:
            raise InvalidCredentialsError()
        user = await self.lock_user(user.user_id)
        if user is None or not await run_in_threadpool(self.password_hash.verify, data.password, user.password_hash):
            raise InvalidCredentialsError()
        if self.password_hash.needs_upgrade(user.password_hash):
            user.password_hash = await run_in_threadpool(self.password_hash.hash, data.password)

        settings = get_settings()
        factor = await self.session.get(MfaFactor, user.user_id)
        challenge = secrets.token_bytes(32)
        flow_token = secrets.token_urlsafe(32)
        secret = None
        uri = None
        if factor is None:
            step = "enroll"
            secret = new_totp_secret()
            uri = "otpauth://totp/" + quote("Harp:" + user.username, safe="") + "?" + urlencode({
                "secret": secret, "issuer": "Harp", "algorithm": "SHA1", "digits": 6, "period": 30,
            })
            options = generate_registration_options(
                rp_id=settings.rp_id, rp_name="Harp", user_name=user.username,
                user_id=user.user_id.bytes, challenge=challenge, timeout=FLOW_SECONDS * 1000,
                authenticator_selection=AuthenticatorSelectionCriteria(
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
            )
        else:
            step = "verify"
            options = generate_authentication_options(
                rp_id=settings.rp_id, challenge=challenge, timeout=FLOW_SECONDS * 1000,
                allow_credentials=[PublicKeyCredentialDescriptor(id=factor.credential_id)],
                user_verification=UserVerificationRequirement.REQUIRED,
            )

        now = int(time.time())
        await self.session.execute(delete(AuthFlow).where(AuthFlow.expires <= now))
        self.session.add(AuthFlow(
            token_hash=token_hash(flow_token), user_id=user.user_id, purpose=step,
            challenge=challenge, expires=now + FLOW_SECONDS, attempts=0,
            totp_secret=secret_cipher().encrypt(secret.encode()).decode() if secret else None,
        ))
        await self.session.commit()
        return AuthChallenge(
            step=step, flow_token=flow_token, public_key=json.loads(options_to_json(options)),
            totp_secret=secret, totp_uri=uri,
        )

    async def complete(self, data: CompleteAuthentication) -> Token:
        digest = token_hash(data.flow_token)
        flow = await self.session.get(AuthFlow, digest)
        if flow is None:
            raise InvalidCredentialsError()

        # All authentication and reset operations lock the user first.
        user = await self.lock_user(flow.user_id)
        flow = await self.session.get(AuthFlow, digest, populate_existing=True)
        if user is None or flow is None or flow.expires <= int(time.time()) or flow.attempts >= MAX_ATTEMPTS:
            raise InvalidCredentialsError()

        factor = await self.session.get(MfaFactor, user.user_id, populate_existing=True)
        settings = get_settings()
        try:
            if flow.purpose == "enroll" and factor is None and flow.totp_secret:
                secret = secret_cipher().decrypt(flow.totp_secret.encode()).decode()
                step = verify_totp(secret, data.code)
                if step is None:
                    raise ValueError("Invalid code")
                result = verify_registration_response(
                    credential=data.credential, expected_challenge=flow.challenge,
                    expected_rp_id=settings.rp_id, expected_origin=settings.public_origin,
                    require_user_verification=True,
                )
                factor = MfaFactor(
                    user_id=user.user_id, totp_secret=flow.totp_secret,
                    credential_id=result.credential_id, public_key=result.credential_public_key,
                    sign_count=result.sign_count, last_totp_step=step,
                )
                self.session.add(factor)
            elif flow.purpose == "verify" and factor is not None:
                secret = secret_cipher().decrypt(factor.totp_secret.encode()).decode()
                step = verify_totp(secret, data.code, factor.last_totp_step)
                if step is None:
                    raise ValueError("Invalid code")
                result = verify_authentication_response(
                    credential=data.credential, expected_challenge=flow.challenge,
                    expected_rp_id=settings.rp_id, expected_origin=settings.public_origin,
                    credential_public_key=factor.public_key, credential_current_sign_count=factor.sign_count,
                    require_user_verification=True,
                )
                if result.credential_id != factor.credential_id:
                    raise ValueError("Invalid credential")
                factor.sign_count = result.new_sign_count
                factor.last_totp_step = step
            else:
                raise ValueError("Invalid flow")
        except (ValueError, TypeError, KeyError, WebAuthnException, InvalidToken) as error:
            flow.attempts += 1
            if flow.attempts >= MAX_ATTEMPTS:
                await self.session.delete(flow)
            await self.session.commit()
            raise InvalidCredentialsError() from error

        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=settings.access_token_expires_minutes)
        claims = TokenClaims(user_id=user.user_id, session_id=uuid4())
        self.session.add(AuthSession(session_id=claims.session_id, user_id=user.user_id, expires_at=expires))
        await self.session.execute(delete(AuthFlow).where(AuthFlow.user_id == user.user_id))
        await self.session.commit()
        return Token(access_token=create_jwt_token(claims, now, expires), token_type="Bearer")
