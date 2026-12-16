export type User = { username: string; email: string };
export type AuthChallenge = {
  step: 'enroll' | 'verify';
  flow_token: string;
  public_key: Record<string, unknown>;
  totp_secret: string | null;
  totp_uri: string | null;
};
export type AuthToken = { access_token: string; token_type: string };
export type UserRole = 'ADMIN' | 'USER' | 'GUEST';
export type Profile = User & { role: UserRole };
export type AdminUser = Profile & { user_id: string };
export type Recipient = Pick<User, 'username'>;

export type EncryptionMethod = 'RSA_ENCRYPT' | 'KUZNYECHIK';
export type CryptoParameters = {
  sender_id: string;
  rsa: {key_id: string; modulus: string; exponent: number} | null;
  kuznyechik: {key_id: string; key: string; mac_key: string};
};
export type MessageStatus = 'stored' | 'delivered' | 'read';
export type Receipt = {
  message_id: string;
  receiver?: string;
  encrypt_type: 'PLAIN' | EncryptionMethod;
  created_at: string;
  status?: MessageStatus;
};
export type OutgoingMessage = {
  client_message_id: string;
  receiver: string;
  encrypt_type: EncryptionMethod;
  key_id: string;
  ciphertext: string;
};
export type ConversationMessage = Receipt & {
  message: string;
  direction: 'incoming' | 'outgoing';
};
export type AdminMessage = Receipt & { sender: string; message: string };
export type AdminMessagePage = { items: AdminMessage[]; next_cursor: string | null };
export const cipherNames: Record<Receipt['encrypt_type'], string> = {
  PLAIN: 'Открытый текст', RSA_ENCRYPT: 'RSA 32768', KUZNYECHIK: 'Кузнечик',
};
export type DocumentSummary = {
  document_id: string;
  owner: string;
  created_at: string;
  message_count: number;
  sha256: string;
};
export type DocumentPage = { items: DocumentSummary[]; next_cursor: string | null };
export type HistoryPage = {
  items: ConversationMessage[];
  next_cursor: string | null;
};

export type ConversationSummary = {
  username: string;
  last_message_at: string;
  unread_count: number;
};

type ErrorBody = {
  error?: { code?: string; message?: string; request_id?: string };
  detail?: string | { loc: (string | number)[]; msg: string }[];
};

export class ApiError extends Error {
  constructor(readonly status: number, readonly body?: ErrorBody) {
    const detail = body?.detail;
    super(body?.error?.message ?? (
      typeof detail === 'string' ? detail :
      Array.isArray(detail) ? detail.map(({ loc, msg }) => `${loc.at(-1)} — ${msg}`).join(', ') :
      `Ошибка сервера (HTTP ${status}).`
    ));
  }
}

type RequestOptions = {
  token?: string;
  body?: object;
  signal?: AbortSignal;
  method?: 'POST' | 'PATCH';
  expectEmpty?: boolean;
  blob?: boolean;
};

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = new Headers({ Accept: options.blob
    ? 'application/pdf, application/x-pem-file, application/json' : 'application/json' });
  if (options.token) headers.set('Authorization', `Bearer ${options.token}`);
  if (options.body) headers.set('Content-Type', 'application/json');

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: options.method ?? (options.body ? 'POST' : 'GET'),
      headers,
      signal: options.signal,
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
  } catch (failure) {
    if (options.signal?.aborted) throw failure;
    throw new Error('Не удалось подключиться к API. Проверьте соединение.');
  }

  if (options.blob && response.ok) return await response.blob() as T;
  if (options.expectEmpty && response.ok) return undefined as T;
  const data = await response.json().catch(() => undefined);
  if (!response.ok) throw new ApiError(response.status, data);
  if (data === undefined) throw new Error('API вернул ответ в неожиданном формате.');
  return data as T;
}

async function findUser(token: string, username: string, signal?: AbortSignal): Promise<Recipient | null> {
  const query = new URLSearchParams({ username });
  try {
    return await request<Recipient>(`/users/search?${query}`, { token, signal });
  } catch (failure) {
    if (failure instanceof ApiError && failure.status === 404) return null;
    throw failure;
  }
}

export const api = {
  signUp: (body: { username: string; email: string; password: string }) =>
    request<User>('/users/signup', { body }),
  login: (body: { login: string; password: string }) =>
    request<AuthChallenge>('/auth/login/', { body }),
  completeAuth: (body: { flow_token: string; code: string; credential: object }) =>
    request<AuthToken>('/auth/complete', { body }),
  forgotPassword: (email: string) =>
    request<{ message: string }>('/auth/password/forgot', { body: { email } }),
  resetPassword: (token: string, password: string) =>
    request<void>('/auth/password/reset', { body: { token, password }, expectEmpty: true }),
  me: (token: string, signal?: AbortSignal) => request<Profile>('/users/me', { token, signal }),
  logout: (token: string) => request<void>('/auth/logout/', { token, method: 'POST', expectEmpty: true }),
  adminUsers: (token: string, signal?: AbortSignal) => request<AdminUser[]>('/admin/users/all', { token, signal }),
  changeUserRole: (token: string, userId: string, role: 'USER' | 'GUEST', signal?: AbortSignal) =>
    request<AdminUser>(`/admin/users/${encodeURIComponent(userId)}/role`, {
      token, method: 'PATCH', body: { role }, signal,
    }),
  conversations: (token: string, signal?: AbortSignal) =>
    request<ConversationSummary[]>('/messages/conversations', { token, signal }),
  markReceipts: (token: string, messageIds: string[], status: 'delivered' | 'read', signal?: AbortSignal) =>
    request<void>('/messages/receipts/', {
      token, body: { message_ids: messageIds, status }, expectEmpty: true, signal,
    }),
  findUser,
  cryptoParameters: (token: string, signal?: AbortSignal) =>
    request<CryptoParameters>('/messages/crypto/parameters', {token, signal}),
  adminMessages: (token: string, sender: string, cursor: string | null, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (sender) query.set('sender', sender);
    if (cursor) query.set('cursor', cursor);
    return request<AdminMessagePage>(`/admin/messages?${query}`, {token, signal});
  },
  documents: (token: string, admin: boolean, owner: string, cursor: string | null, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (admin && owner) query.set('owner', owner);
    if (cursor) query.set('cursor', cursor);
    return request<DocumentPage>(`${admin ? '/admin' : ''}/documents?${query}`, {token, signal});
  },
  createDocument: (token: string, signal?: AbortSignal) =>
    request<DocumentSummary>('/documents', {token, method: 'POST', signal}),
  downloadDocument: (token: string, admin: boolean, id: string, signal?: AbortSignal) =>
    request<Blob>(`${admin ? '/admin' : ''}/documents/${encodeURIComponent(id)}`, {token, signal, blob: true}),
  signingCertificate: (token: string, signal?: AbortSignal) =>
    request<Blob>('/documents/signing-certificate', {token, signal, blob: true}),
  history: (token: string, username: string, cursor: string | null, signal?: AbortSignal) => {
    const query = new URLSearchParams({ username });
    if (cursor) query.set('cursor', cursor);
    return request<HistoryPage>(`/messages/?${query}`, { token, signal });
  },
  send: (token: string, message: OutgoingMessage, signal?: AbortSignal) =>
    request<Receipt>('/messages/', { token, signal, body: message }),
};
