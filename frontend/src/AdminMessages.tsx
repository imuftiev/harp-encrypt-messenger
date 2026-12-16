import {useEffect, useState} from 'react';
import {api, ApiError, cipherNames} from './api';
import type {AdminMessagePage} from './api';

type Props = {token: string; expire: () => void};
type Query = {sender: string; cursor: string | null};

export function AdminMessages({token, expire}: Props) {
    const [username, setUsername] = useState('');
    const [query, setQuery] = useState<Query | null>({sender: '', cursor: null});
    const [appliedSender, setAppliedSender] = useState('');
    const [page, setPage] = useState<AdminMessagePage | null>(null);
    const [error, setError] = useState('');

    useEffect(() => {
        if (!query) return;
        const controller = new AbortController();
        const {signal} = controller;
        const {sender, cursor} = query;
        api.adminMessages(token, sender, cursor, signal).then((result) => {
            if (signal.aborted) return;
            setPage((previous) => ({
                items: cursor && previous ? [...previous.items, ...result.items] : result.items,
                next_cursor: result.next_cursor,
            }));
            setAppliedSender(sender);
        }).catch((failure: unknown) => {
            if (signal.aborted) return;
            if (failure instanceof ApiError && failure.status === 401) {
                expire();
                return;
            }
            if (failure instanceof ApiError && failure.status === 403) {
                setError('Просмотр сообщений доступен администратору.');
                return;
            }
            if (failure instanceof ApiError && failure.body?.error?.code === 'user_not_found') {
                setError('Отправитель с таким именем не найден.');
                return;
            }
            setError(failure instanceof Error ? failure.message : 'Не удалось загрузить сообщения.');
        }).finally(() => {
            if (!signal.aborted) setQuery(null);
        });
        return () => controller.abort();
    }, [expire, query, token]);

    return <section className="card users-card admin-messages screen-enter" aria-labelledby="admin-history-title">
        <h1 id="admin-history-title" className="page-title">Сообщения пользователей</h1>
        <form className="users-toolbar" onSubmit={(event) => {
            event.preventDefault();
            setError('');
            setPage(null);
            setQuery({sender: username.trim(), cursor: null});
        }}>
            <label htmlFor="sender-filter">Имя отправителя</label>
            <div className="search">
                <input id="sender-filter" value={username} maxLength={64} placeholder="Все отправители"
                       onChange={(event) => setUsername(event.target.value)} />
                <button className="secondary" aria-busy={query !== null} disabled={query !== null}>Найти</button>
            </div>
        </form>
        {query && <p className="muted" role="status">Загружаем сообщения…</p>}
        {error && <p className="error" role="alert">{error}</p>}
        {page?.items.length === 0 && <p className="muted">Сообщений пока нет.</p>}
        {!!page?.items.length && <div className="table-scroll">
            <table>
                <thead><tr>
                    <th>Отправитель</th><th>Получатель</th><th>Сообщение</th><th>Шифр</th><th>Время</th>
                </tr></thead>
                <tbody>{page.items.map((item) => <tr key={item.message_id}>
                    <td>{item.sender}</td>
                    <td>{item.receiver}</td>
                    <td className="admin-message-text">{item.message}</td>
                    <td>{cipherNames[item.encrypt_type]}</td>
                    <td><time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString('ru-RU')}</time></td>
                </tr>)}</tbody>
            </table>
        </div>}
        {page?.next_cursor && <button type="button" className="secondary" disabled={query !== null} onClick={() => {
            setError('');
            setQuery({sender: appliedSender, cursor: page.next_cursor});
        }}>Загрузить ещё</button>}
    </section>;
}
