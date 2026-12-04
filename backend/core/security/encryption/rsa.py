"""RSA primitives and RSAES-OAEP with SHA-256/MGF1 (RFC 8017)."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache
from hashlib import sha256
from hmac import compare_digest
from math import gcd, lcm, prod
import secrets

RSA_BITS = 32_768
PUBLIC_EXPONENT = 65_537
_HASH_SIZE = 32


def _xor(left: bytes, right: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(left, right))


def _mgf1(seed: bytes, length: int) -> bytes:
    return b"".join(
        sha256(seed + counter.to_bytes(4, "big")).digest()
        for counter in range((length + _HASH_SIZE - 1) // _HASH_SIZE)
    )[:length]


@dataclass(frozen=True)
class PublicKey:
    modulus: int
    exponent: int = PUBLIC_EXPONENT

    @property
    def size(self) -> int:
        return (self.modulus.bit_length() + 7) // 8

    @property
    def key_id(self) -> str:
        return sha256(self.modulus.to_bytes(self.size, "big")).hexdigest()

    def encrypt(self, message: bytes, label: bytes) -> bytes:
        padding = self.size - len(message) - 2 * _HASH_SIZE - 2
        if padding < 0:
            raise ValueError("Message is too long for RSA-OAEP")
        block = sha256(label).digest() + b"\x00" * padding + b"\x01" + message
        seed = secrets.token_bytes(_HASH_SIZE)
        masked_block = _xor(block, _mgf1(seed, len(block)))
        encoded = b"\x00" + _xor(seed, _mgf1(masked_block, _HASH_SIZE)) + masked_block
        return pow(int.from_bytes(encoded, "big"), self.exponent, self.modulus).to_bytes(self.size, "big")


@dataclass(frozen=True)
class PrivateKey:
    p: int = field(repr=False)
    q: int = field(repr=False)
    public: PublicKey = field(init=False)
    _dp: int = field(init=False, repr=False)
    _dq: int = field(init=False, repr=False)
    _q_inv: int = field(init=False, repr=False)

    def __post_init__(self):
        if self.p <= 2 or self.q <= 2 or self.p == self.q:
            raise ValueError("Invalid RSA factors")
        public = PublicKey(self.p * self.q)
        exponent = pow(public.exponent, -1, lcm(self.p - 1, self.q - 1))
        object.__setattr__(self, "public", public)
        object.__setattr__(self, "_dp", exponent % (self.p - 1))
        object.__setattr__(self, "_dq", exponent % (self.q - 1))
        object.__setattr__(self, "_q_inv", pow(self.q, -1, self.p))

    def decrypt(self, ciphertext: bytes, label: bytes) -> bytes:
        if len(ciphertext) != self.public.size or self.public.size < 2 * _HASH_SIZE + 2:
            raise ValueError("Invalid RSA-OAEP ciphertext")
        modulus = self.public.modulus
        number = int.from_bytes(ciphertext, "big")
        if number >= modulus:
            raise ValueError("Invalid RSA-OAEP ciphertext")

        while True:
            blind = 2 + secrets.randbelow(modulus - 2)
            if gcd(blind, modulus) == 1:
                break
        blinded = number * pow(blind, self.public.exponent, modulus) % modulus
        m1 = pow(blinded, self._dp, self.p)
        m2 = pow(blinded, self._dq, self.q)
        representative = (m2 + self.q * ((m1 - m2) * self._q_inv % self.p)) * pow(blind, -1, modulus) % modulus
        if pow(representative, self.public.exponent, modulus) != number:
            raise ValueError("Invalid RSA-OAEP ciphertext")

        encoded = representative.to_bytes(self.public.size, "big")
        masked_seed, masked_block = encoded[1:1 + _HASH_SIZE], encoded[1 + _HASH_SIZE:]
        seed = _xor(masked_seed, _mgf1(masked_block, _HASH_SIZE))
        decoded = _xor(masked_block, _mgf1(seed, len(masked_block)))
        invalid = int(encoded[0] != 0) | int(not compare_digest(decoded[:_HASH_SIZE], sha256(label).digest()))
        suffix = decoded[_HASH_SIZE:]
        found = 0
        separator = 0
        for index, value in enumerate(suffix):
            searching = 1 - found
            first_one = searching & int(value == 1)
            invalid |= searching & int(value not in (0, 1))
            separator += index * first_one
            found |= first_one
        if invalid or not found:
            raise ValueError("Invalid RSA-OAEP ciphertext")
        return suffix[separator + 1:]


@lru_cache(maxsize=1)
def _small_prime_product() -> int:
    primes = []
    for value in range(3, 10_000, 2):
        if all(value % prime for prime in primes if prime * prime <= value):
            primes.append(value)
    return prod(primes)


def _probably_prime(candidate: int, rounds: int = 40) -> bool:
    odd = candidate - 1
    twos = (odd & -odd).bit_length() - 1
    odd >>= twos
    for _ in range(rounds):
        witness = pow(2 + secrets.randbelow(candidate - 3), odd, candidate)
        if witness in (1, candidate - 1):
            continue
        for _ in range(twos - 1):
            witness = witness * witness % candidate
            if witness == candidate - 1:
                break
        else:
            return False
    return True


def _generate_prime(bits: int) -> int:
    small = _small_prime_product()
    while True:
        candidate = secrets.randbits(bits - 2) | (3 << (bits - 2)) | 1
        if gcd(candidate, small) == 1 and (candidate - 1) % PUBLIC_EXPONENT and _probably_prime(candidate):
            return candidate


def generate_key(bits: int = RSA_BITS) -> PrivateKey:
    if bits < 1024 or bits % 2:
        raise ValueError("Invalid RSA key size")
    with ProcessPoolExecutor(max_workers=2) as pool:
        first = pool.submit(_generate_prime, bits // 2)
        second = pool.submit(_generate_prime, bits // 2)
        p, q = first.result(), second.result()
        while abs(p - q).bit_length() <= bits // 2 - 100:
            q = pool.submit(_generate_prime, bits // 2).result()
    return PrivateKey(p, q)
