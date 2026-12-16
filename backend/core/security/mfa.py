"""TOTP, encrypted secrets and opaque tokens used by the authentication flow."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from functools import lru_cache

from cryptography.fernet import Fernet

from core.settings.settings import get_settings


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@lru_cache
def secret_cipher() -> Fernet:
    key = get_settings().secret_key.get_secret_value().encode()
    derived = hmac.digest(key, b"harp:mfa:totp:v1", "sha256")
    return Fernet(base64.urlsafe_b64encode(derived))


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp_code(secret: str, step: int) -> str:
    padded = secret + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded)
    digest = hmac.digest(key, struct.pack(">Q", step), "sha1")
    offset = digest[-1] & 15
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7fffffff
    return f"{value % 1_000_000:06d}"


def verify_totp(secret: str, code: str, last_step: int = -1, now: int | None = None) -> int | None:
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return None
    step = (int(time.time()) if now is None else now) // 30
    for candidate in (step, step - 1, step + 1):
        if candidate > last_step and candidate >= 0 and hmac.compare_digest(totp_code(secret, candidate), code):
            return candidate
    return None
