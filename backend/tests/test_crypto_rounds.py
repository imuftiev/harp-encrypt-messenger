import json
from pathlib import Path
import unittest
from unittest.mock import call, patch

from core.security.encryption import kuznyechik, rsa, streebog


_VECTORS = json.loads((Path(__file__).parent / "fixtures" / "crypto_rounds.json").read_text(encoding="utf-8"))
_STREEBOG_MESSAGE = b"0123456789" * 6 + b"012"


class StreebogRoundTest(unittest.TestCase):
    def test_all_twelve_rounds_and_thirteen_keys(self):
        vector = _VECTORS["streebog"]
        real_lps = streebog._lps
        states = []

        def record_lps(value):
            result = real_lps(value)
            states.append(f"{result:0128x}")
            return result

        with patch.object(streebog, "_lps", side_effect=record_lps) as lps:
            result = streebog._compress(0, 0, int(vector["padded_message"], 16))

        # K1, state after round 1, K2, state after round 2, ..., K13.
        self.assertEqual(len(states), 25)
        self.assertEqual(lps.call_args_list[1], call(int(vector["first_xor"], 16)))
        for number, (actual, expected) in enumerate(zip(states[::2], vector["keys"], strict=True), 1):
            with self.subTest(round_key=number):
                self.assertEqual(actual, expected)
        for number, (actual, expected) in enumerate(zip(states[1::2], vector["states"], strict=True), 1):
            with self.subTest(round=number):
                self.assertEqual(actual, expected)
        self.assertEqual(f"{result:0128x}", vector["compression_states"][0])

    def test_padding_and_final_compression_steps(self):
        vector = _VECTORS["streebog"]
        block = int(vector["padded_message"], 16)
        real_compress = streebog._compress
        states = []

        def record_compress(counter, state, message):
            result = real_compress(counter, state, message)
            states.append(f"{result:0128x}")
            return result

        with patch.object(streebog, "_compress", side_effect=record_compress) as compress:
            result = streebog.streebog512(_STREEBOG_MESSAGE)

        compress.assert_has_calls([
            call(0, 0, block),
            call(0, int(vector["compression_states"][0], 16), 504),
            call(0, int(vector["compression_states"][1], 16), block),
        ])
        self.assertEqual(compress.call_count, 3)
        for stage, actual, expected in zip(("message", "counter", "checksum"), states,
                                           vector["compression_states"], strict=True):
            with self.subTest(stage=stage):
                self.assertEqual(actual, expected)
        # RFC 6986 prints the vector most significant byte first.
        self.assertEqual(result, bytes.fromhex(vector["compression_states"][-1])[::-1])

    def test_streebog256_initial_key_and_first_round(self):
        vector = _VECTORS["streebog"]["mode_256_first"]
        real_lps = streebog._lps
        first_outputs = []

        def record_first_lps(value):
            result = real_lps(value)
            if len(first_outputs) < 2:
                first_outputs.append(f"{result:0128x}")
            return result

        with patch.object(streebog, "_lps", side_effect=record_first_lps) as lps:
            streebog.streebog256(_STREEBOG_MESSAGE)

        self.assertEqual(lps.call_args_list[0], call(int("01" * 64, 16)))
        self.assertEqual(first_outputs, [vector["initial_key"], vector["first_round"]])


class KuznyechikRoundTest(unittest.TestCase):
    def setUp(self):
        self.vector = _VECTORS["kuznyechik"]
        self.cipher = kuznyechik.Kuznyechik(bytes.fromhex("".join(self.vector["keys"][:2])))

    def test_all_ten_round_keys(self):
        for number, (actual, expected) in enumerate(zip(self.cipher._keys, self.vector["keys"], strict=True), 1):
            with self.subTest(round_key=number):
                self.assertEqual(actual.hex(), expected)

    def test_nine_lsx_rounds_and_the_final_xor(self):
        plaintext = bytes.fromhex(self.vector["plaintext"])
        real_linear = kuznyechik._linear
        states = []

        def record_linear(block):
            result = real_linear(block)
            states.append(result.hex())
            return result

        with (
            patch.object(kuznyechik, "_xor", wraps=kuznyechik._xor) as xor,
            patch.object(kuznyechik, "_linear", side_effect=record_linear) as linear,
        ):
            ciphertext = self.cipher.encrypt_block(plaintext)

        self.assertEqual(xor.call_args_list[0], call(plaintext, self.cipher._keys[0]))
        self.assertEqual(linear.call_args_list[0], call(bytes.fromhex(self.vector["first_substitution"])))
        self.assertEqual(kuznyechik._xor(plaintext, self.cipher._keys[0]).hex(), self.vector["first_xor"])
        for number, (actual, expected) in enumerate(zip(states, self.vector["states"], strict=True), 1):
            with self.subTest(round=number):
                self.assertEqual(actual, expected)
        self.assertEqual(xor.call_args_list[-1],
                         call(bytes.fromhex(self.vector["states"][-1]), self.cipher._keys[-1]))
        self.assertEqual(ciphertext.hex(), self.vector["ciphertext"])


class RsaStepTest(unittest.TestCase):
    def setUp(self):
        self.vector = _VECTORS["rsa"]
        self.key = rsa.PrivateKey(self.number("p"), self.number("q"))

    def number(self, name):
        return int(self.vector[name], 16)

    def octets(self, name):
        return bytes.fromhex(self.vector[name])

    def test_mgf1_counter_blocks(self):
        seed = self.octets("seed")
        mask = self.octets("db_mask")
        for size in (0, 1, 32, 33, 64, len(mask)):
            with self.subTest(size=size):
                self.assertEqual(rsa._mgf1(seed, size), mask[:size])
        self.assertEqual(rsa._mgf1(self.octets("masked_db"), 32), self.octets("seed_mask"))

    def test_oaep_encoding_and_rsa_public_operation(self):
        seed, data_block = self.octets("seed"), self.octets("data_block")
        with (
            patch.object(rsa.secrets, "token_bytes", return_value=seed) as random_bytes,
            patch.object(rsa, "_mgf1", wraps=rsa._mgf1) as mask,
            patch.object(rsa, "_xor", wraps=rsa._xor) as xor,
            patch.object(rsa, "pow", wraps=pow, create=True) as exponentiate,
        ):
            ciphertext = self.key.public.encrypt(self.octets("message"), self.octets("label"))

        random_bytes.assert_called_once_with(32)
        self.assertEqual(mask.call_args_list, [call(seed, len(data_block)), call(self.octets("masked_db"), 32)])
        self.assertEqual(xor.call_args_list,
                         [call(data_block, self.octets("db_mask")), call(seed, self.octets("seed_mask"))])
        exponentiate.assert_called_once_with(self.number("encoded"), self.key.public.exponent, self.key.public.modulus)
        self.assertEqual(ciphertext, self.octets("ciphertext"))

    def test_blinding_crt_and_oaep_decoding(self):
        self.assertEqual((self.key._dp, self.key._dq, self.key._q_inv),
                         (self.number("dp"), self.number("dq"), self.number("q_inv")))
        partials = {}

        def record_pow(base, exponent, modulus):
            result = pow(base, exponent, modulus)
            if modulus in (self.key.p, self.key.q):
                partials[modulus] = result
            return result

        with (
            patch.object(rsa.secrets, "randbelow", return_value=self.vector["blinding_factor"] - 2),
            patch.object(rsa, "pow", side_effect=record_pow, create=True) as exponentiate,
            patch.object(rsa, "_mgf1", wraps=rsa._mgf1) as mask,
        ):
            message = self.key.decrypt(self.octets("ciphertext"), self.octets("label"))

        self.assertEqual(partials, {self.key.p: self.number("m1"), self.key.q: self.number("m2")})
        exponentiate.assert_called_with(self.number("encoded"), self.key.public.exponent, self.key.public.modulus)
        self.assertEqual(mask.call_args_list,
                         [call(self.octets("masked_db"), 32), call(self.octets("seed"), len(self.octets("data_block")))])
        self.assertEqual(message, self.octets("message"))

    def test_miller_rabin_witness_rounds(self):
        # For p=17 and base 3, the successive squares are 9, 13, and finally -1 mod 17.
        # 2047 = 23 * 89 passes base 2 but fails base 3.
        cases = (
            (17, (3,), True, 1),
            (2047, (2,), True, 1),
            (2047, (2, 3), False, 2),
            (2047, (3, 2), False, 1),
        )
        for candidate, bases, expected, checked in cases:
            with self.subTest(candidate=candidate, bases=bases):
                with patch.object(rsa.secrets, "randbelow", side_effect=[base - 2 for base in bases]) as random_base:
                    self.assertIs(rsa._probably_prime(candidate, rounds=len(bases)), expected)
                self.assertEqual(random_base.call_args_list, [call(candidate - 3)] * checked)
