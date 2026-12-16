import {StrictMode, useCallback, useEffect, useRef, useState} from 'react';
import type {FormEvent, ReactNode} from 'react';
import {createRoot} from 'react-dom/client';
import {api, ApiError} from './api';
import type {AdminUser, AuthChallenge, ConversationMessage, CryptoParameters, EncryptionMethod, OutgoingMessage, Profile, Recipient} from './api';
import {Conversation} from './Conversation';
import {ForgotPassword, MfaStep, ResetPassword} from './AuthSecurity';
import {AdminMessages} from './AdminMessages';
import {Documents} from './Documents';
import {sealMessage} from './messageCrypto';
import {ConversationList} from './ConversationList';
import './style.css';

type Session = { token: string; user: Profile };
type AuthState =
    | { status: 'signedOut'; notice?: string }
    | { status: 'checking'; token: string }
    | { status: 'restoreFailed'; token: string; message: string }
    | { status: 'signedIn'; session: Session };
const messageLimit = 255;
const sessionTokenKey = 'harp.accessToken';
const conversationKey = 'harp.activeConversation';
const expiredNotice = 'Сеанс истёк. Войдите снова.';
function readResetToken(): string | null {
    const params = new URLSearchParams(window.location.hash.slice(1));
    const token = params.get('reset');
    if (token) window.history.replaceState(null, '', window.location.pathname + window.location.search);
    return token;
}

const initialResetToken = readResetToken();
const initial = (name: string) => Array.from(name)[0]?.toUpperCase();

function readSessionValue(key: string) {
    try {
        return sessionStorage.getItem(key);
    } catch {
        return null;
    }
}

function storeSessionValue(key: string, value: string | null) {
    try {
        if (value === null) {
            sessionStorage.removeItem(key);
        } else {
            sessionStorage.setItem(key, value);
        }
    } catch {
        // The current page can still work if browser storage is unavailable.
    }
}

function readInitialAuth(): AuthState {
    const token = readSessionValue(sessionTokenKey);
    return token ? {status: 'checking', token} : {status: 'signedOut'};
}

function HarpMark() {
    return <span className="mark" aria-hidden="true"><i/><i/><i/><i/></span>;
}

function Auth({onLogin, notice}: { onLogin: (session: Session) => void; notice: string }) {
    const [signUp, setSignUp] = useState(false);
    const [forgot, setForgot] = useState(false);
    const [challenge, setChallenge] = useState<AuthChallenge | null>(null);
    const [login, setLogin] = useState('');
    const [error, setError] = useState('');
    const [status, setStatus] = useState(notice);
    const [busy, setBusy] = useState(false);

    async function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const form = event.currentTarget;
        const data = new FormData(form);
        const password = String(data.get('password'));
        setError('');
        setStatus('');
        setBusy(true);
        try {
            if (signUp) {
                const user = await api.signUp({
                    username: String(data.get('username')),
                    email: String(data.get('email')),
                    password,
                });
                setLogin(user.username);
                setStatus('Аккаунт создан. Введите пароль, чтобы войти.');
                setSignUp(false);
            } else {
                setChallenge(await api.login({login, password}));
            }
        } catch (failure) {
            setError(failure instanceof ApiError && failure.body?.error?.code === 'INVALID'
                ? 'Проверьте имя пользователя, почту и пароль.'
                : (failure as Error).message);
        } finally {
            setBusy(false);
        }
    }

    if (challenge) return <MfaStep challenge={challenge} onCancel={() => setChallenge(null)}
        onComplete={async (token) => {
            const user = await api.me(token);
            onLogin({token, user});
        }}/>;
    if (forgot) return <ForgotPassword onBack={() => setForgot(false)}/>;

    return <section className="card auth">
        <div className="tabs" role="group" aria-label="Доступ к аккаунту">
            <button type="button" disabled={busy} aria-pressed={!signUp} onClick={() => {
                setSignUp(false);
                setError('');
                setStatus('');
            }}>Вход
            </button>
            <button type="button" disabled={busy} aria-pressed={signUp} onClick={() => {
                setSignUp(true);
                setError('');
                setStatus('');
            }}>Регистрация
            </button>
        </div>
        <h1>{signUp ? 'Создайте аккаунт' : 'Вход в Harp'}</h1>
        <form onSubmit={submit} key={String(signUp)}>
            {signUp ? <>
                <label>Имя пользователя<input name="username" autoComplete="username" required minLength={3}
                                              maxLength={16}/></label>
                <label>Почта<input name="email" type="email" autoComplete="email" required/></label>
            </> : <label>Имя пользователя или почта<input name="login" autoComplete="username" value={login}
                                                          onChange={(event) => setLogin(event.target.value)} required/></label>}
            <label>Пароль<input name="password" type="password"
                                autoComplete={signUp ? 'new-password' : 'current-password'}
                                minLength={signUp ? 8 : undefined} maxLength={256} required/></label>
            {status && <p className="notice" role="status">{status}</p>}
            {error && <p className="error" role="alert">{error}</p>}
            <button className="primary" aria-busy={busy}
                    disabled={busy}>{busy ? 'Подождите…' : signUp ? 'Создать аккаунт' : 'Войти'}</button>
        </form>
        {!signUp && <button className="text-button" type="button" disabled={busy}
                            onClick={() => setForgot(true)}>Забыли пароль?</button>}
    </section>;
}

function Messenger({session, active, expire}: { session: Session; active: boolean; expire: () => void }) {
    const [recipient, setRecipient] = useState<Recipient | null>(() => {
        const username = readSessionValue(conversationKey);
        return username ? {username} : null;
    });
    const [username, setUsername] = useState(recipient?.username ?? '');
    const [body, setBody] = useState('');
    const [sent, setSent] = useState<ConversationMessage[]>([]);
    const [failedMessage, setFailedMessage] = useState<OutgoingMessage | null>(null);
    const [mode, setMode] = useState<EncryptionMethod>('KUZNYECHIK');
    const [parameters, setParameters] = useState<CryptoParameters | null>(null);
    const [keyError, setKeyError] = useState('');
    const [keyRequest, setKeyRequest] = useState(0);
    const [searching, setSearching] = useState(false);
    const [sending, setSending] = useState(false);
    const [searchError, setSearchError] = useState('');
    const [sendError, setSendError] = useState('');
    const [sendStatus, setSendStatus] = useState('');
    const request = useRef<AbortController | null>(null);
    const bodyLength = Array.from(body).length;

    useEffect(() => () => request.current?.abort(), []);

    useEffect(() => {
        const controller = new AbortController();
        const {signal} = controller;
        api.cryptoParameters(session.token, signal).then((result) => {
            if (!signal.aborted) setParameters(result);
        }).catch((failure: unknown) => {
            if (signal.aborted) return;
            if (failure instanceof ApiError && failure.status === 401) {
                expire();
                return;
            }
            setKeyError(failure instanceof Error ? failure.message : 'Не удалось загрузить ключи.');
        });
        return () => controller.abort();
    }, [expire, keyRequest, session.token]);

    function chooseRecipient(username: string) {
        setUsername(username);
        setRecipient({username});
        setFailedMessage((message) => message?.receiver === username ? message : null);
        setSearchError('');
        setSendError('');
        setSendStatus('');
        storeSessionValue(conversationKey, username);
    }

    async function search(event: FormEvent) {
        event.preventDefault();
        if (request.current || !username) return;
        const controller = new AbortController();
        const {signal} = controller;
        request.current = controller;

        setRecipient(null);
        setSearchError('');
        setSendError('');
        setSendStatus('');
        setSearching(true);
        try {
            const user = await api.findUser(session.token, username, signal);
            if (signal.aborted) return;
            if (user) {
                chooseRecipient(user.username);
            } else {
                setSearchError('Пользователь с таким именем не найден.');
            }
        } catch (failure) {
            if (signal.aborted) return;
            if (failure instanceof ApiError && failure.status === 401) {
                expire();
                return;
            }
            setSearchError(failure instanceof Error ? failure.message : 'Не удалось найти получателя.');
        } finally {
            request.current = null;
            if (!signal.aborted) setSearching(false);
        }
    }

    async function send(event: FormEvent) {
        event.preventDefault();
        if (request.current || !recipient || !parameters || !body.trim() || bodyLength > messageLimit) return;
        const controller = new AbortController();
        const {signal} = controller;
        let message = failedMessage;
        request.current = controller;

        setSending(true);
        setSendError('');
        setSendStatus('');
        try {
            message ??= await sealMessage(mode, recipient.username, body, parameters);
            if (signal.aborted) return;
            const receipt = await api.send(session.token, message, signal);
            if (signal.aborted) return;

            const saved: ConversationMessage = {
                ...receipt,
                receiver: receipt.receiver ?? message.receiver,
                message: body,
                direction: 'outgoing',
            };
            setSent((current) => [saved, ...current.filter((item) => item.message_id !== saved.message_id)]);
            setBody('');
            setFailedMessage(null);
            setSendStatus('Сообщение сохранено сервером.');
        } catch (failure) {
            if (signal.aborted) return;
            if (failure instanceof ApiError && failure.status === 401) {
                expire();
                return;
            }
            setFailedMessage(message);
            setSendError(failure instanceof Error ? failure.message : 'Не удалось отправить сообщение.');
        } finally {
            request.current = null;
            if (!signal.aborted) setSending(false);
        }
    }

    return <div className="screen-enter">
        <header className="workspace-heading">
            <h1 className="page-title">Сообщения</h1>
        </header>
        <div className="workspace">
            <ConversationList token={session.token} selected={recipient?.username} active={active}
                              disabled={searching || sending} sentCount={sent.length}
                              select={chooseRecipient} expire={expire}/>
            <section className="card compose" aria-labelledby="recipient-title">
                <h2 id="recipient-title">Получатель</h2>
                <form onSubmit={search}>
                    <label htmlFor="recipient">Точное имя пользователя</label>
                    <div className="search">
                        <input id="recipient" value={username} required disabled={searching || sending}
                               onChange={(event) => {
                                   setUsername(event.target.value);
                                   setRecipient(null);
                                   storeSessionValue(conversationKey, null);
                                   setFailedMessage(null);
                                   setSearchError('');
                                   setSendError('');
                                   setSendStatus('');
                               }}/>
                        <button className="secondary" aria-busy={searching}
                                disabled={searching || sending}>{searching ? 'Поиск…' : 'Найти'}</button>
                    </div>
                    {searchError && <p className="error" role="alert">{searchError}</p>}
                </form>
                {recipient && <div className="recipient" role="status">
                    <span className="avatar" aria-hidden="true">{initial(recipient.username)}</span>
                    <div><strong>{recipient.username}</strong><small>Получатель выбран</small></div>
                </div>}
                <form className="message-form" onSubmit={send}>
                    <label>Сообщение<textarea value={body} required disabled={sending} rows={5}
                                              onChange={(event) => {
                                                  setBody(event.target.value);
                                                  setFailedMessage(null);
                                                  setSendError('');
                                                  setSendStatus('');
                                              }} aria-describedby="message-length"/></label>
                    <label>Шифр
                        <select value={mode} disabled={sending || !parameters} onChange={(event) => {
                            setMode(event.target.value as EncryptionMethod);
                            setFailedMessage(null);
                            setSendError('');
                        }}>
                            <option value="KUZNYECHIK">Кузнечик</option>
                            <option value="RSA_ENCRYPT" disabled={!parameters?.rsa}>RSA 32768</option>
                        </select>
                    </label>
                    {keyError && <p className="error" role="alert">{keyError}</p>}
                    {!parameters && !keyError && <p role="status" className="muted">Загружаем ключи…</p>}
                    {(keyError || parameters?.rsa === null) && <div className="key-status">
                        {parameters?.rsa === null && <small>Ключ RSA 32768 ещё не создан.</small>}
                        <button className="secondary" type="button" disabled={sending} onClick={() => {
                            setKeyError('');
                            setParameters(null);
                            setKeyRequest((value) => value + 1);
                        }}>Обновить ключи</button>
                    </div>}
                    <div className="meta"><span>История доступна участникам и администратору.</span>
                        <span id="message-length"
                              className={bodyLength > messageLimit ? 'error' : ''}>{bodyLength} / {messageLimit}</span>
                    </div>
                    {sendError && <p className="error" role="alert">{sendError}</p>}
                    {sendStatus && <p className="notice" role="status">{sendStatus}</p>}
                    <button className="primary send-button" aria-busy={sending}
                            disabled={!recipient || !parameters || (mode === 'RSA_ENCRYPT' && !parameters.rsa)
                                || !body.trim() || bodyLength > messageLimit || searching || sending}>
                        {sending ? 'Отправка…' : failedMessage ? 'Повторить отправку' : 'Отправить'}
                    </button>
                </form>
            </section>
            {recipient
                ? <Conversation key={recipient.username} token={session.token}
                                username={recipient.username} active={active}
                                sent={sent.filter((item) => item.receiver === recipient.username)}
                                expire={expire}/>
                : <section className="card activity empty-conversation" aria-labelledby="history-title">
                    <h2 id="history-title">Переписка</h2>
                    <p className="muted">Выбери диалог или найди получателя по нику.</p>
                  </section>}
        </div>
    </div>;
}

function AdminUsers({token, expire}: { token: string; expire: () => void }) {
    const [users, setUsers] = useState<AdminUser[]>([]);
    const [query, setQuery] = useState('');
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    const [requestNumber, setRequestNumber] = useState(0);
    const [changingUser, setChangingUser] = useState<string | null>(null);
    const [roleError, setRoleError] = useState('');
    const changeRequest = useRef<AbortController | null>(null);

    useEffect(() => () => changeRequest.current?.abort(), []);

    useEffect(() => {
        const controller = new AbortController();
        const {signal} = controller;

        async function loadUsers() {
            try {
                const result = await api.adminUsers(token, signal);
                if (!signal.aborted) setUsers(result);
            } catch (failure) {
                if (signal.aborted) return;
                if (failure instanceof ApiError && failure.status === 401) {
                    expire();
                    return;
                }
                if (failure instanceof ApiError && failure.status === 403) {
                    setError('Для просмотра пользователей нужны права администратора.');
                    return;
                }
                setError(failure instanceof Error ? failure.message : 'Не удалось загрузить пользователей.');
            } finally {
                if (!signal.aborted) setLoading(false);
            }
        }

        void loadUsers();
        return () => controller.abort();
    }, [expire, requestNumber, token]);

    function reload() {
        setLoading(true);
        setError('');
        setRequestNumber((number) => number + 1);
    }

    async function toggleAccess(user: AdminUser) {
        if (changeRequest.current || user.role === 'ADMIN') return;
        const controller = new AbortController();
        const {signal} = controller;
        changeRequest.current = controller;
        setChangingUser(user.user_id);
        setRoleError('');
        try {
            const updated = await api.changeUserRole(token, user.user_id, user.role === 'GUEST' ? 'USER' : 'GUEST', signal);
            if (!signal.aborted) {
                setUsers((current) => current.map((item) => item.user_id === updated.user_id ? updated : item));
            }
        } catch (failure) {
            if (signal.aborted) return;
            if (failure instanceof ApiError && failure.status === 401) {
                expire();
                return;
            }
            setRoleError(failure instanceof Error ? failure.message : 'Не удалось изменить доступ.');
        } finally {
            changeRequest.current = null;
            if (!signal.aborted) setChangingUser(null);
        }
    }

    const filteredUsers = users.filter((user) =>
        `${user.username} ${user.email}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase())
    );

    return <div className="screen-enter">
        <div className="page-heading">
            <div><h1 className="page-title">Пользователи</h1><p className="muted">Зарегистрированные аккаунты</p></div>
            <button className="secondary" onClick={reload}
                    aria-busy={loading} disabled={loading || changingUser !== null}>
                {loading ? 'Загрузка…' : 'Обновить'}</button>
        </div>
        <section className="card users-card" aria-label="Список пользователей">
            <div className="users-toolbar">
                <label htmlFor="user-filter">Поиск по имени или почте</label>
                <input id="user-filter" type="search" value={query} onChange={(event) => setQuery(event.target.value)}
                       placeholder="Начните вводить…"/>
                {!loading && !error && <span className="user-count">{filteredUsers.length} из {users.length}</span>}
            </div>
            {error && <div className="empty-state"><p className="error" role="alert">{error}</p>
                <button className="secondary" onClick={reload}>Попробовать снова</button>
            </div>}
            {roleError && <p className="error" role="alert">{roleError}</p>}
            {loading && <p className="empty-state muted" role="status">Загружаем пользователей…</p>}
            {!loading && !error && filteredUsers.length === 0 &&
                <p className="empty-state muted">{users.length ? 'Ничего не найдено.' : 'Пока нет зарегистрированных пользователей.'}</p>}
            {!loading && !error && filteredUsers.length > 0 && <div className="table-scroll">
                <table>
                    <thead>
                    <tr>
                        <th>Пользователь</th>
                        <th>Электронная почта</th>
                        <th>Доступ</th>
                        <th>Действие</th>
                    </tr>
                    </thead>
                    <tbody>{filteredUsers.map((user) => <tr key={user.user_id}>
                        <td><span className="user-name"><span className="avatar"
                                                              aria-hidden="true">{initial(user.username)}</span>{user.username}</span>
                        </td>
                        <td>{user.email}</td>
                        <td>{user.role === 'ADMIN' ? 'Администратор' : user.role === 'GUEST' ? 'Приостановлен' : 'Пользователь'}</td>
                        <td>{user.role !== 'ADMIN' && <button type="button" className="secondary"
                              disabled={changingUser !== null} onClick={() => void toggleAccess(user)}>
                            {changingUser === user.user_id ? 'Сохраняем…' : user.role === 'GUEST' ? 'Восстановить' : 'Приостановить'}
                        </button>}</td>
                    </tr>)}</tbody>
                </table>
            </div>}
        </section>
    </div>;
}

function App() {
    const [auth, setAuth] = useState(readInitialAuth);
    const [resetToken, setResetToken] = useState(initialResetToken);
    useEffect(() => {
        function onHashChange() {
            const token = readResetToken();
            if (token) setResetToken(token);
        }
        window.addEventListener('hashchange', onHashChange);
        return () => window.removeEventListener('hashchange', onHashChange);
    }, []);
    const [page, setPage] = useState<'messages' | 'documents' | 'users' | 'adminMessages' | 'adminDocuments'>('messages');
    const session = !resetToken && auth.status === 'signedIn' ? auth.session : null;
    const isAdmin = session?.user.role === 'ADMIN';


    const clearSession = useCallback((notice?: string) => {
        storeSessionValue(sessionTokenKey, null);
        storeSessionValue(conversationKey, null);
        setAuth({status: 'signedOut', notice});
        setPage('messages');
    }, []);

    const expire = useCallback(() => clearSession(expiredNotice), [clearSession]);

    useEffect(() => {
        if (auth.status !== 'checking') return;

        const {token} = auth;
        const controller = new AbortController();
        const {signal} = controller;

        async function restoreSession() {
            try {
                const user = await api.me(token, signal);
                if (signal.aborted) return;
                setAuth({status: 'signedIn', session: {token, user}});
            } catch (failure) {
                if (signal.aborted) return;
                if (failure instanceof ApiError && failure.status === 401) {
                    expire();
                    return;
                }
                const message = failure instanceof Error ? failure.message : 'Не удалось проверить сессию.';
                setAuth({status: 'restoreFailed', token, message});
            }
        }

        void restoreSession();
        return () => controller.abort();
    }, [auth, expire]);

    function signIn(nextSession: Session) {
        storeSessionValue(sessionTokenKey, nextSession.token);
        setAuth({status: 'signedIn', session: nextSession});
    }

    function signOut(token: string) {
        clearSession();
        void api.logout(token).catch(() => {
            // Keep the tab signed out if the revoke request cannot reach the server.
        });
    }

    let content: ReactNode;
    switch (auth.status) {
        case 'signedOut':
            content = <Auth onLogin={signIn} notice={auth.notice ?? ''}/>;
            break;
        case 'checking':
            content = <section className="card auth">
                <h1 role="status">Проверяем сессию…</h1>
            </section>;
            break;
        case 'restoreFailed':
            content = <section className="card auth">
                <h1>Не удалось восстановить вход</h1>
                <p className="error" role="alert">{auth.message}</p>
                <div className="search">
                    <button className="primary" type="button"
                            onClick={() => setAuth({status: 'checking', token: auth.token})}>Повторить проверку</button>
                    <button className="secondary" type="button" onClick={() => signOut(auth.token)}>Выйти</button>
                </div>
            </section>;
            break;
        case 'signedIn':
            content = auth.session.user.role === 'GUEST'
                ? <section className="card auth">
                    <h1>Доступ к сообщениям приостановлен</h1>
                    <p className="muted">Обратись к администратору Harp.</p>
                  </section>
                : <>
                    <div hidden={page !== 'messages'}>
                        <Messenger session={auth.session} active={page === 'messages'} expire={expire}/>
                    </div>
                    {page === 'documents' && <Documents token={auth.session.token} expire={expire}/>}
                    {isAdmin && page === 'users' && <AdminUsers token={auth.session.token} expire={expire}/>}
                    {isAdmin && page === 'adminMessages' && <AdminMessages token={auth.session.token} expire={expire}/>}
                    {isAdmin && page === 'adminDocuments' && <Documents key="admin" admin
                                                                      token={auth.session.token} expire={expire}/>}
                  </>;
            break;
    }

    return <div className="shell">
        <header className="top">
            <div className="brand"><HarpMark/> Harp</div>
            {session && <div className="account">
                {session.user.role !== 'GUEST' && <nav className="nav-tabs" aria-label="Основная навигация">
                    <button aria-current={page === 'messages' ? 'page' : undefined}
                            onClick={() => setPage('messages')}>Диалоги</button>
                    <button aria-current={page === 'documents' ? 'page' : undefined}
                            onClick={() => setPage('documents')}>Мои PDF</button>
                    {isAdmin && <>
                        <button aria-current={page === 'users' ? 'page' : undefined}
                                onClick={() => setPage('users')}>Пользователи</button>
                        <button aria-current={page === 'adminMessages' ? 'page' : undefined}
                                onClick={() => setPage('adminMessages')}>Все сообщения</button>
                        <button aria-current={page === 'adminDocuments' ? 'page' : undefined}
                                onClick={() => setPage('adminDocuments')}>Все PDF</button>
                    </>}
                </nav>}
                <span className="account-name">{session.user.username}</span>
                <button className="secondary" type="button" onClick={() => signOut(session.token)}>Выйти</button>
            </div>}
        </header>
        <main>{resetToken ? <ResetPassword token={resetToken} onBack={() => {
            clearSession();
            setResetToken(null);
        }}/> : content}</main>
    </div>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>);
