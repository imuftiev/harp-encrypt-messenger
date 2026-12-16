"""Versioned password hashes with a separate legacy Argon2 verifier."""

from hmac import compare_digest
from secrets import token_bytes

from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError

from .encryption.streebog import pbkdf2_streebog


class PasswordHasher:
    scheme = "pbkdf2-streebog512"
    rounds = 4096
    salt_size = 16
    digest_size = 32

    def hash(self, password: str) -> str:
        salt = token_bytes(self.salt_size)
        digest = pbkdf2_streebog(password.encode(), salt, self.rounds, self.digest_size)
        return f"${self.scheme}${self.rounds}${salt.hex()}${digest.hex()}"

    def verify(self, password: str, stored: str) -> bool:
        if stored.startswith("$argon2"):
            try:
                return PasswordHash.recommended().verify(password, stored)
            except PwdlibError:
                return False
        try:
            prefix, scheme, count, salt_hex, digest_hex = stored.split("$")
            rounds = int(count)
            salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
        except ValueError:
            return False
        if (
                prefix or scheme != self.scheme or not 1 <= rounds <= 32768
                or len(salt) != self.salt_size or len(expected) != self.digest_size
        ):
            return False
        return compare_digest(pbkdf2_streebog(password.encode(), salt, rounds, self.digest_size), expected)

    @staticmethod
    def needs_upgrade(stored: str) -> bool:
        return stored.startswith("$argon2")
