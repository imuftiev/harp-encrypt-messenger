import type {CryptoParameters, EncryptionMethod, OutgoingMessage} from './api';

function unhex(value: string) {
    return Uint8Array.from(value.match(/../g) ?? [], (byte) => Number.parseInt(byte, 16));
}

const pi = unhex(
    'fceedd11cf6e3116fbc4fada23c5044de977f0db932e99ba1736f1bb14cd5fc1' +
    'f918655ae25cef21811c3c428b018e4f058402aee36a8fa0060bed987fd4d31f' +
    'eb342c51eac848abf22a68a2fd3aceccb5700e56080c7612bf7213479cb75d87' +
    '15a19629107b9ac7f391786f9d9eb2b13275193dff358a7e6d54c680c3bd0d57' +
    'dff524a93ea843c9d779d6f67c22b903e00fecde7a94b0bcdce828504e330a4a' +
    'a79760731e0062441ab83882649f2641ad454692275e552f8ca3a57d69d5953b' +
    '0758b34086ac1df730376be488d9e789e11b83494c3ff8fe8d53aa90cad88561' +
    '207167a42d2b095bcb9b25d0bee56c5259a674d2e6f4b4c0d166afc2394b63b6',
);
const coefficients = [148, 32, 133, 16, 194, 192, 1, 251, 1, 192, 194, 16, 133, 32, 148, 1];
const utf8 = new TextEncoder();

function multiply(left: number, right: number) {
    let result = 0;
    while (right) {
        if (right & 1) result ^= left;
        left = ((left << 1) & 255) ^ (left & 128 ? 0xc3 : 0);
        right >>= 1;
    }
    return result;
}

const table = coefficients.map((coefficient) =>
    Uint8Array.from({length: 256}, (_, byte) => multiply(byte, coefficient)),
);

function concat(...parts: Uint8Array[]) {
    const result = new Uint8Array(parts.reduce((size, part) => size + part.length, 0));
    let offset = 0;
    for (const part of parts) {
        result.set(part, offset);
        offset += part.length;
    }
    return result;
}

function xor(left: Uint8Array, right: Uint8Array) {
    return Uint8Array.from(left, (value, index) => value ^ right[index]);
}

function linear(input: Uint8Array) {
    const block = new Uint8Array(input);
    for (let round = 0; round < 16; round++) {
        let head = 0;
        for (let index = 0; index < 16; index++) head ^= table[index][block[index]];
        block.copyWithin(1, 0, 15);
        block[0] = head;
    }
    return block;
}

const constants = Array.from({length: 32}, (_, index) => {
    const block = new Uint8Array(16);
    block[15] = index + 1;
    return linear(block);
});

export class Kuznyechik {
    private readonly keys: Uint8Array[];

    constructor(key: Uint8Array) {
        if (key.length !== 32) throw new Error('Неверная длина ключа Кузнечика.');
        let left = key.slice(0, 16);
        let right = key.slice(16);
        this.keys = [left, right];
        for (let offset = 0; offset < 32; offset += 8) {
            for (const constant of constants.slice(offset, offset + 8)) {
                const next = xor(linear(xor(left, constant).map((byte) => pi[byte])), right);
                right = left;
                left = next;
            }
            this.keys.push(left, right);
        }
    }

    encryptBlock(block: Uint8Array) {
        if (block.length !== 16) throw new Error('Неверная длина блока Кузнечика.');
        for (const key of this.keys.slice(0, 9)) block = linear(xor(block, key).map((byte) => pi[byte]));
        return xor(block, this.keys[9]);
    }

    ctr(nonce: Uint8Array, data: Uint8Array) {
        if (nonce.length !== 12 || data.length > 16 * 2 ** 32) throw new Error('Неверные параметры CTR.');
        const counter = concat(nonce, new Uint8Array(4));
        const view = new DataView(counter.buffer);
        const result = new Uint8Array(data.length);
        for (let offset = 0; offset < data.length; offset += 16) {
            view.setUint32(12, offset / 16);
            const stream = this.encryptBlock(counter);
            result.set(xor(data.subarray(offset, offset + 16), stream), offset);
        }
        return result;
    }
}

async function hash(data: Uint8Array) {
    return new Uint8Array(await crypto.subtle.digest('SHA-256', new Uint8Array(data)));
}

async function mgf1(seed: Uint8Array, length: number) {
    const chunks = await Promise.all(Array.from({length: Math.ceil(length / 32)}, async (_, index) => {
        const input = concat(seed, new Uint8Array(4));
        new DataView(input.buffer).setUint32(seed.length, index);
        return hash(input);
    }));
    return concat(...chunks).slice(0, length);
}

function modPow(base: bigint, exponent: bigint, modulus: bigint) {
    let result = 1n;
    while (exponent > 0) {
        if (exponent & 1n) result = (result * base) % modulus;
        base = (base * base) % modulus;
        exponent >>= 1n;
    }
    return result;
}

async function rsaEncrypt(message: Uint8Array, label: Uint8Array, parameters: NonNullable<CryptoParameters['rsa']>) {
    const size = parameters.modulus.length / 2;
    if (size !== 4096 || message.length > size - 66) throw new Error('Неверные параметры RSA 32768.');
    const seed = crypto.getRandomValues(new Uint8Array(32));
    const data = concat(await hash(label), new Uint8Array(size - message.length - 66), Uint8Array.of(1), message);
    const maskedData = xor(data, await mgf1(seed, data.length));
    const encoded = concat(Uint8Array.of(0), xor(seed, await mgf1(maskedData, 32)), maskedData);
    const hex = Array.from(encoded, (byte) => byte.toString(16).padStart(2, '0')).join('');
    const number = modPow(BigInt('0x' + hex), BigInt(parameters.exponent), BigInt('0x' + parameters.modulus));
    return unhex(number.toString(16).padStart(2 * size, '0'));
}

function decode64(encoded: string) {
    return Uint8Array.from(atob(encoded), (char) => char.charCodeAt(0));
}

async function kuzEncrypt(message: Uint8Array, context: Uint8Array, parameters: CryptoParameters['kuznyechik']) {
    const nonce = crypto.getRandomValues(new Uint8Array(12));
    const ciphertext = new Kuznyechik(decode64(parameters.key)).ctr(nonce, message);
    const body = concat(nonce, ciphertext);
    const key = await crypto.subtle.importKey(
        'raw', decode64(parameters.mac_key), {name: 'HMAC', hash: 'SHA-256'}, false, ['sign'],
    );
    const contextLength = Uint8Array.of(context.length >> 8, context.length & 255);
    const signed = concat(utf8.encode('harp-kuz-ctr-hmac-v1\0'), contextLength, context, body);
    const tag = new Uint8Array(await crypto.subtle.sign('HMAC', key, signed));
    return concat(body, tag);
}

export async function sealMessage(
    mode: EncryptionMethod, receiver: string, text: string, keys: CryptoParameters,
): Promise<OutgoingMessage> {
    if (!crypto.subtle) throw new Error('Для шифрования открой Harp через HTTPS или localhost.');
    const clientId = crypto.randomUUID();
    const context = concat(
        utf8.encode('harp-message-v1\0'),
        unhex(keys.sender_id.replaceAll('-', '')),
        unhex(clientId.replaceAll('-', '')),
        utf8.encode(receiver),
    );
    const plaintext = utf8.encode(text);
    let sealed: Uint8Array;
    let keyId: string;
    if (mode === 'RSA_ENCRYPT') {
        if (!keys.rsa) throw new Error('Ключ RSA 32768 ещё не создан.');
        sealed = await rsaEncrypt(plaintext, context, keys.rsa);
        keyId = keys.rsa.key_id;
    } else {
        sealed = await kuzEncrypt(plaintext, context, keys.kuznyechik);
        keyId = keys.kuznyechik.key_id;
    }
    return {
        encrypt_type: mode,
        receiver,
        client_message_id: clientId,
        key_id: keyId,
        ciphertext: btoa(String.fromCharCode(...sealed)),
    };
}
