from base64 import b64decode, b64encode
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from core.exception.exceptions import InvalidMessageError
from core.security.encryption.kuznyechik import Kuznyechik
from core.security.encryption.messages import MessageCrypto, message_context, seal_kuznyechik
from core.security.encryption.rsa import generate_key
from core.security.encryption.streebog import StreebogHmac, pbkdf2_streebog, streebog512
from model.encryption import Encryption


class CryptoTest(unittest.TestCase):
    def test_streebog512_rfc6986(self):
        message = b"0123456789" * 6 + b"012"
        self.assertEqual(
            streebog512(message).hex(),
            "1b54d01a4af5b9d5cc3d86d68d285462b19abc2475222f35c085122be4ba1ffa00"
            "ad30f8767b3a82384c6574f024c311e2a481332b08ef7f41797891c1646f48",
        )

    def test_hmac_and_pbkdf2(self):
        message = bytes.fromhex("0126bdb87800af214341456563780100")
        self.assertEqual(
            StreebogHmac(bytes(range(32)), 32).digest(message).hex(),
            "a1aa5f7de402d7b3d323f2991c8d4534013137010a83754fd0af6d7cd4922ed9",
        )
        self.assertEqual(
            pbkdf2_streebog(b"password", b"salt", 4096, 64).hex(),
            "e52deb9a2d2aaff4e2ac9d47a41f34c20376591c67807f0477e32549dc341bc7"
            "867c09841b6d58e29d0347c996301d55df0d34e47cf68f4e3c2cdaf1d9ab86c3",
        )

    def test_kuznyechik_rfc7801(self):
        key = bytes.fromhex("8899aabbccddeeff0011223344556677fedcba98765432100123456789abcdef")
        raw = bytes.fromhex("1122334455667700ffeeddccbbaa9988")
        self.assertEqual(Kuznyechik(key).encrypt_block(raw).hex(), "7f679d90bebc24305a468d42b9d4edcd")

    def test_context_and_integrity(self):
        with TemporaryDirectory() as keys:
            crypto = MessageCrypto(Path(keys))
            sender, client_id = uuid4(), uuid4()
            params = crypto.parameters(sender)["kuznyechik"]
            label = message_context(sender, "bob", client_id)
            wire = seal_kuznyechik(b"Hello", label, b64decode(params["key"]), b64decode(params["mac_key"]))
            payload = b64encode(wire).decode()
            self.assertEqual(crypto.decode(Encryption.KUZNYECHIK, params["key_id"], payload, sender, "bob", client_id), "Hello")
            with self.assertRaises(InvalidMessageError):
                crypto.decode(Encryption.KUZNYECHIK, params["key_id"], payload, sender, "alice", client_id)
            different = b64encode(wire[:-1] + bytes((wire[-1] ^ 1,))).decode()
            with self.assertRaises(InvalidMessageError):
                crypto.decode(Encryption.KUZNYECHIK, params["key_id"], different, sender, "bob", client_id)

    def test_rsa_oaep_round_trip(self):
        # A smaller ephemeral modulus keeps the pure-Python keygen in the test suite short.
        key = generate_key(2048)
        text, label = b"Encrypted by the test", b"Harp context"
        first, second = key.public.encrypt(text, label), key.public.encrypt(text, label)
        self.assertNotEqual(first, second)
        self.assertEqual(key.decrypt(first, label), text)
        with self.assertRaises(ValueError):
            key.decrypt(first, b"Another context")
