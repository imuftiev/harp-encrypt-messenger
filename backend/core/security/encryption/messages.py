"""Server keys and authenticated message envelopes shared with the web client."""

from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from functools import lru_cache
from hashlib import sha256
from hmac import compare_digest, digest
import json
import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile
from uuid import UUID

from core.exception.exceptions import InvalidMessageError, KeyUnavailableError
from model.encryption import Encryption

from .kuznyechik import Kuznyechik
from .rsa import RSA_BITS, PrivateKey, generate_key

_KUZ_CONTEXT = b"harp-kuz-ctr-hmac-v1\x00"


def _encode(data: bytes) -> str:
    return b64encode(data).decode("ascii")


def message_context(sender_id: UUID, receiver: str, client_id: UUID) -> bytes:
    return b"harp-message-v1\x00" + sender_id.bytes + client_id.bytes + receiver.encode()


def _mac(mac_key: bytes, context: bytes, body: bytes) -> bytes:
    return digest(mac_key, _KUZ_CONTEXT + len(context).to_bytes(2, "big") + context + body, "sha256")


def seal_kuznyechik(message: bytes, context: bytes, key: bytes, mac_key: bytes) -> bytes:
    nonce = secrets.token_bytes(12)
    body = nonce + Kuznyechik(key).ctr(nonce, message)
    return body + _mac(mac_key, context, body)


def _open_kuznyechik(wire: bytes, context: bytes, key: bytes, mac_key: bytes) -> bytes:
    if not 44 < len(wire) <= 44 + 4 * 255:
        raise ValueError("Invalid Kuznyechik envelope length")
    body, signature = wire[:-32], wire[-32:]
    if not compare_digest(signature, _mac(mac_key, context, body)):
        raise ValueError("Invalid Kuznyechik authentication tag")
    return Kuznyechik(key).ctr(body[:12], body[12:])


def _write_key_once(path: Path, data: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
            path.hardlink_to(temp_path)
        finally:
            temp_path.unlink(missing_ok=True)


@lru_cache(maxsize=4)
def _load_rsa(path: Path, modified: int) -> PrivateKey:
    data = json.loads(path.read_text())
    factors = data["p"], data["q"]
    if any(not isinstance(value, str) or len(value) != RSA_BITS // 8 for value in factors):
        raise ValueError("Invalid RSA-32768 factor length")
    key = PrivateKey(*(int(value, 16) for value in factors))
    if key.public.modulus.bit_length() != RSA_BITS:
        raise ValueError("The RSA modulus has the wrong width")
    return key


class MessageCrypto:
    def __init__(self, directory: Path):
        self.directory = directory

    def _kuz_keys(self, sender_id: UUID) -> tuple[str, bytes, bytes]:
        path = self.directory / "kuznyechik.key"
        try:
            try:
                master = path.read_bytes()
            except FileNotFoundError:
                try:
                    _write_key_once(path, secrets.token_bytes(32))
                except FileExistsError:
                    pass
                master = path.read_bytes()
        except OSError as error:
            raise KeyUnavailableError("Kuznyechik key is unavailable") from error
        if len(master) != 32:
            raise KeyUnavailableError("Kuznyechik key is invalid")
        key_id = sha256(b"harp-kuz-v1" + master).hexdigest()
        key = digest(master, b"harp-kuz-encryption-v1\x00" + sender_id.bytes, "sha256")
        mac_key = digest(master, b"harp-kuz-authentication-v1\x00" + sender_id.bytes, "sha256")
        return key_id, key, mac_key

    def _rsa_key(self) -> PrivateKey | None:
        path = self.directory / "rsa32k.json"
        try:
            return _load_rsa(path, path.stat().st_mtime_ns)
        except FileNotFoundError:
            return None
        except (OSError, KeyError, TypeError, ValueError) as error:
            raise KeyUnavailableError("RSA-32768 key is invalid or unavailable") from error

    def parameters(self, sender_id: UUID) -> dict:
        key_id, key, mac_key = self._kuz_keys(sender_id)
        private = self._rsa_key()
        public = None if private is None else private.public
        return {
            "sender_id": sender_id,
            "kuznyechik": {"key_id": key_id, "key": _encode(key), "mac_key": _encode(mac_key)},
            "rsa": None if public is None else {
                "key_id": public.key_id, "modulus": format(public.modulus, "x"), "exponent": public.exponent,
            },
        }

    def generate_rsa(self) -> Path:
        path = self.directory / "rsa32k.json"
        if path.exists():
            raise FileExistsError(path)
        key = generate_key()
        _write_key_once(path, json.dumps({"p": format(key.p, "x"), "q": format(key.q, "x")}).encode())
        return path

    @lru_cache(maxsize=128)
    def _decrypt_rsa(self, key: PrivateKey, wire: bytes, context: bytes) -> bytes:
        return key.decrypt(wire, context)

    def decode(
        self, algorithm: Encryption, key_id: str, ciphertext: str,
        sender_id: UUID, receiver: str, client_id: UUID,
    ) -> str:
        context = message_context(sender_id, receiver, client_id)
        try:
            wire = b64decode(ciphertext, validate=True)
            if _encode(wire) != ciphertext:
                raise ValueError("Noncanonical ciphertext")
            if algorithm == Encryption.KUZNYECHIK:
                actual, key, mac_key = self._kuz_keys(sender_id)
                if key_id != actual:
                    raise KeyUnavailableError("Kuznyechik key ID is unavailable")
                plaintext = _open_kuznyechik(wire, context, key, mac_key)
            elif algorithm == Encryption.RSA_ENCRYPT:
                rsa = self._rsa_key()
                if rsa is None or rsa.public.key_id != key_id:
                    raise KeyUnavailableError("RSA-32768 key ID is unavailable")
                plaintext = self._decrypt_rsa(rsa, wire, context)
            else:
                raise ValueError("Unsupported message algorithm")

            text = plaintext.decode("utf-8")
            if not text.strip() or len(text) > 255 or "\x00" in text:
                raise ValueError("Invalid message text")
        except (Base64Error, ValueError) as error:
            raise InvalidMessageError() from error
        return text
