"""A software authenticator for testing WebAuthn verification without hardware."""

import base64
import hashlib
import json
import secrets
import struct

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec


def encoded(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


class VirtualAuthenticator:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = secrets.token_bytes(32)
        self.count = 0

    def respond(self, challenge: dict) -> dict:
        options = challenge["public_key"]
        enrolling = challenge["step"] == "enroll"
        client_data = json.dumps({
            "type": "webauthn.create" if enrolling else "webauthn.get",
            "challenge": options["challenge"], "origin": "http://localhost:8080", "crossOrigin": False,
        }, separators=(",", ":")).encode()
        rp_hash = hashlib.sha256(b"localhost").digest()
        common = {"id": encoded(self.credential_id), "rawId": encoded(self.credential_id), "type": "public-key"}
        if enrolling:
            numbers = self.key.public_key().public_numbers()
            cose = cbor2.dumps({
                1: 2, 3: -7, -1: 1,
                -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big"),
            })
            auth_data = (rp_hash + b"\x45" + struct.pack(">I", self.count) + bytes(16)
                         + struct.pack(">H", len(self.credential_id)) + self.credential_id + cose)
            attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
            return {**common, "response": {
                "clientDataJSON": encoded(client_data), "attestationObject": encoded(attestation),
            }}
        self.count += 1
        auth_data = rp_hash + b"\x05" + struct.pack(">I", self.count)
        signature = self.key.sign(auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
        return {**common, "response": {
            "clientDataJSON": encoded(client_data), "authenticatorData": encoded(auth_data),
            "signature": encoded(signature), "userHandle": None,
        }}
