import type { AuthChallenge } from './api';

function decode(value: string): ArrayBuffer {
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/');
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index);
  return bytes.buffer;
}

function encode(value: ArrayBuffer): string {
  const bytes = new Uint8Array(value);
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

type Descriptor = Omit<PublicKeyCredentialDescriptor, 'id'> & { id: string };
type CreationOptions = Omit<PublicKeyCredentialCreationOptions, 'challenge' | 'user' | 'excludeCredentials'> & {
  challenge: string;
  user: Omit<PublicKeyCredentialUserEntity, 'id'> & { id: string };
  excludeCredentials?: Descriptor[];
};
type RequestOptions = Omit<PublicKeyCredentialRequestOptions, 'challenge' | 'allowCredentials'> & {
  challenge: string;
  allowCredentials?: Descriptor[];
};

function descriptors(values?: Descriptor[]): PublicKeyCredentialDescriptor[] | undefined {
  return values?.map((value) => ({ ...value, id: decode(value.id) }));
}

export async function usePasskey(challenge: AuthChallenge): Promise<object> {
  if (!window.isSecureContext || !window.PublicKeyCredential || !navigator.credentials) {
    throw new Error('Для ключа доступа нужен поддерживаемый браузер и HTTPS или localhost.');
  }

  let credential: Credential | null;
  if (challenge.step === 'enroll') {
    const options = challenge.public_key as CreationOptions;
    credential = await navigator.credentials.create({ publicKey: {
      ...options,
      challenge: decode(options.challenge),
      user: { ...options.user, id: decode(options.user.id) },
      excludeCredentials: descriptors(options.excludeCredentials),
    } });
  } else {
    const options = challenge.public_key as RequestOptions;
    credential = await navigator.credentials.get({ publicKey: {
      ...options, challenge: decode(options.challenge), allowCredentials: descriptors(options.allowCredentials),
    } });
  }

  if (!(credential instanceof PublicKeyCredential)) throw new Error('Проверка ключа отменена.');
  const response = credential.response;
  const common = {
    id: credential.id, rawId: encode(credential.rawId), type: credential.type,
    clientExtensionResults: credential.getClientExtensionResults(),
  };
  if (response instanceof AuthenticatorAttestationResponse) {
    return { ...common, response: {
      clientDataJSON: encode(response.clientDataJSON), attestationObject: encode(response.attestationObject),
      transports: response.getTransports?.() ?? [],
    } };
  }
  if (response instanceof AuthenticatorAssertionResponse) {
    return { ...common, response: {
      clientDataJSON: encode(response.clientDataJSON), authenticatorData: encode(response.authenticatorData),
      signature: encode(response.signature), userHandle: response.userHandle ? encode(response.userHandle) : null,
    } };
  }
  throw new Error('Браузер вернул неизвестный ответ ключа доступа.');
}
