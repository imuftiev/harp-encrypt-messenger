"""Kuznyechik block encryption (RFC 7801), with a 96-bit nonce for CTR."""

from functools import reduce
from operator import xor

from .gost_constants import PI

_COEFFICIENTS = (148, 32, 133, 16, 194, 192, 1, 251, 1, 192, 194, 16, 133, 32, 148, 1)


def _multiply(left: int, right: int) -> int:
    result = 0
    while right:
        if right & 1:
            result ^= left
        left = ((left << 1) & 255) ^ (0xC3 if left & 128 else 0)
        right >>= 1
    return result


_TABLE = tuple(tuple(_multiply(value, coefficient) for value in range(256)) for coefficient in _COEFFICIENTS)


def _xor(left: bytes, right: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(left, right))


def _linear(block: bytes) -> bytes:
    for _ in range(16):
        head = reduce(xor, (row[byte] for row, byte in zip(_TABLE, block)))
        block = bytes((head,)) + block[:15]
    return block


_CONSTANTS = tuple(_linear(number.to_bytes(16, "big")) for number in range(1, 33))


class Kuznyechik:
    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("Kuznyechik requires a 32-byte key")
        left, right = key[:16], key[16:]
        keys = [left, right]
        for offset in range(0, 32, 8):
            for constant in _CONSTANTS[offset:offset + 8]:
                left, right = _xor(_linear(_xor(left, constant).translate(PI)), right), left
            keys.extend((left, right))
        self._keys = tuple(keys)

    def encrypt_block(self, block: bytes) -> bytes:
        if len(block) != 16:
            raise ValueError("Kuznyechik requires a 16-byte block")
        for key in self._keys[:-1]:
            block = _linear(_xor(block, key).translate(PI))
        return _xor(block, self._keys[-1])

    def ctr(self, nonce: bytes, data: bytes) -> bytes:
        if len(nonce) != 12 or len(data) > 16 * 2**32:
            raise ValueError("Invalid Kuznyechik CTR parameters")
        return b"".join(
            _xor(data[offset:offset + 16], self.encrypt_block(nonce + (offset // 16).to_bytes(4, "big")))
            for offset in range(0, len(data), 16)
        )
