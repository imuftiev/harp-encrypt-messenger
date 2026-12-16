"""Print independent GOST checkpoints and benchmark Harp RSA-OAEP."""

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

from core.security.encryption import kuznyechik, rsa, streebog


def show(label, actual, expected):
    ok = actual == expected
    print(f"{label}   {'OK' if ok else 'MISMATCH'}")
    print(f"  Факт {actual}")
    print(f"  Эталон {expected}")
    if not ok:
        raise SystemExit(1)


def print_kuznyechik(data):
    print("КУЗНЕЧИК · ГОСТ Р 34.12-2015 (RFC 7801, §5.4 и §5.5)")
    block = bytes.fromhex(data["plaintext"])
    cipher = kuznyechik.Kuznyechik(bytes.fromhex("".join(data["keys"][:2])))
    for index, (key, expected) in enumerate(zip(cipher._keys, data["keys"], strict=True), 1):
        show(f"K[{index}]", key.hex(), expected)

    actual = []
    first_linear_input = []
    linear = kuznyechik._linear

    def trace_linear(value):
        if not actual:
            first_linear_input.append(value.hex())
        result = linear(value)
        actual.append(result.hex())
        return result

    with patch.object(kuznyechik, "_linear", side_effect=trace_linear):
        encrypted = cipher.encrypt_block(block)
    show("X[K1](m)", kuznyechik._xor(block, cipher._keys[0]).hex(), data["first_xor"])
    show("SX[K1](m)", first_linear_input[0], data["first_substitution"])
    for index, (state, expected) in enumerate(zip(actual, data["states"], strict=True), 1):
        show(f"LSX, раунд {index}", state, expected)
    show("Шифротекст после X[K10]", encrypted.hex(), data["ciphertext"])


def print_streebog(data):
    print("\nСТРИБОГ-512 · ГОСТ Р 34.11-2012 (RFC 6986, §10.1.1)")
    message = b"0123456789" * 6 + b"012"
    block = int.from_bytes(message + b"\x01", "little")
    show("Дополненный блок", f"{block:0128x}", data["padded_message"])
    states, inputs = [], []
    lps = streebog._lps

    def trace_lps(value):
        inputs.append(value)
        result = lps(value)
        states.append(f"{result:0128x}")
        return result

    with patch.object(streebog, "_lps", side_effect=trace_lps):
        compressed = streebog._compress(0, 0, block)
    show("X[K1](m)", f"{inputs[1]:0128x}", data["first_xor"])
    substituted = inputs[1].to_bytes(64, "big").translate(streebog.PI)
    show(
        "SX[K1](m), разложение объединённого LPS",
        substituted.hex(),
        "4645d95fc0beec2c432f8914b62d4efd3e5e37f14b097aead67de417c220b048"
        "2492ac996667e0ebdf45d95fc0beec2c432f8914b62d4efd3e5e37f14b097aea",
    )
    permuted = bytes(substituted[row * 8 + column] for column in range(8) for row in range(8))
    show(
        "PSX[K1](m), разложение объединённого LPS",
        permuted.hex(),
        "46433ed624df433e452f5e7d92452f5ed98937e4acd989375f14f117995f14f1"
        "c0b64bc266c0b64bbe2d092067be2d09ec4e7ab0e0ec4e7a2cfdea48eb2cfdea",
    )
    show("K[1]", states[0], data["keys"][0])
    for index, (state, key) in enumerate(zip(states[1::2], states[2::2], strict=True), 1):
        show(f"LPSX, раунд {index}", state, data["states"][index - 1])
        show(f"K[{index + 1}]", key, data["keys"][index])
    show("g_N(h,m)", f"{compressed:0128x}", data["compression_states"][0])
    after_length = streebog._compress(0, compressed, 504)
    show("g_0(h,N), N=504", f"{after_length:0128x}", data["compression_states"][1])
    final = streebog._compress(0, after_length, block)
    show("g_0(h,Σ), итоговое состояние", f"{final:0128x}", data["compression_states"][2])
    show("Стрибог-512, байты API", streebog.streebog512(message).hex(),
         bytes.fromhex(data["compression_states"][2])[::-1].hex())

    print("\nСТРИБОГ-256 · ГОСТ Р 34.11-2012 (RFC 6986, §10.1.2)")
    states.clear()
    inputs.clear()
    with patch.object(streebog, "_lps", side_effect=trace_lps):
        streebog.streebog256(message)
    show("K[1]", states[0], data["mode_256_first"]["initial_key"])
    show("LPSX, раунд 1", states[1], data["mode_256_first"]["first_round"])


def print_vectors():
    path = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "crypto_rounds.json"
    vectors = json.loads(path.read_text(encoding="utf-8"))
    print_kuznyechik(vectors["kuznyechik"])
    print_streebog(vectors["streebog"])


def benchmark(key_path, bits, repeats):
    if key_path is None:
        start = perf_counter()
        key = rsa.generate_key(bits)
        print(f"Генерация ключа Harp: {perf_counter() - start:.3f} с")
    else:
        factors = json.loads(key_path.read_text())
        key = rsa.PrivateKey(int(factors["p"], 16), int(factors["q"], 16))
        print("Использован готовый тестовый ключ. Время его генерации не измерялось.")
    message = "Проверка скорости RSA-OAEP".encode()
    label = b"harp-benchmark"
    encrypted_times, decrypted_times = [], []
    for _ in range(repeats):
        start = perf_counter()
        ciphertext = key.public.encrypt(message, label)
        encrypted_times.append(perf_counter() - start)
        start = perf_counter()
        recovered = key.decrypt(ciphertext, label)
        decrypted_times.append(perf_counter() - start)
        if recovered != message:
            raise RuntimeError("RSA did not recover the original message")
    print(f"Модуль {key.public.modulus.bit_length()} бит, e={key.public.exponent}, {repeats} измерений")
    print(f"Размер текста {len(message)} байт, размер шифротекста {len(ciphertext)} байт")
    print(f"Шифрование, медиана: {median(encrypted_times) * 1000:.2f} мс")
    print(f"Расшифрование без кэша, медиана: {median(decrypted_times) * 1000:.2f} мс")
    print("Расшифрованный текст совпал во всех испытаниях.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("vectors")
    timing = commands.add_parser("rsa")
    key = timing.add_mutually_exclusive_group()
    key.add_argument("--key", type=Path, help="Local RSA JSON key; never prints its factors")
    key.add_argument("--bits", type=int, default=2048, help="Generate an ephemeral key")
    timing.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.command == "vectors":
        print_vectors()
    elif args.repeats < 1:
        parser.error("--repeats must be positive")
    else:
        benchmark(args.key, args.bits, args.repeats)


if __name__ == "__main__":
    main()
