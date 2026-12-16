import {useEffect, useState} from 'react';
import {api, ApiError, cipherNames} from './api';
import type {ConversationMessage, HistoryPage, MessageStatus} from './api';

const statusLabels: Record<MessageStatus, string> = {
    stored: 'Сохранено сервером',
    delivered: 'Доставлено',
    read: 'Прочитано',
};

type Props = {
    token: string;
    username: string;
    sent: ConversationMessage[];
    active: boolean;
    expire: () => void;
};

type HistoryRequest = {cursor: string | null; background?: boolean};
const checkInterval = 5000;

function mergeHistory(previous: HistoryPage | null, result: HistoryPage, cursor: string | null): HistoryPage {
    if (!previous) return result;
    const seen = new Set(previous.items.map((item) => item.message_id));
    if (cursor) {
        const older = result.items.filter((item) => !seen.has(item.message_id));
        return {...result, items: [...previous.items, ...older]};
    }
    if (!result.items.some((item) => seen.has(item.message_id))) return result;

    const latest = new Set(result.items.map((item) => item.message_id));
    const remaining = previous.items.filter((item) => !latest.has(item.message_id));
    return {
        items: [...result.items, ...remaining],
        next_cursor: remaining.length ? previous.next_cursor : result.next_cursor,
    };
}

export function Conversation({token, username, sent, active, expire}: Props) {
    const [page, setPage] = useState<HistoryPage | null>(null);
    const [request, setRequest] = useState<HistoryRequest | null>({cursor: null});
    const [error, setError] = useState('');

    useEffect(() => {
        if (!active) return;

        const refresh = () => {
            if (document.visibilityState === 'visible') {
                setRequest((pending) => pending ?? {cursor: null, background: true});
            }
        };
        document.addEventListener('visibilitychange', refresh);
        const timer = window.setInterval(refresh, checkInterval);
        return () => {
            document.removeEventListener('visibilitychange', refresh);
            window.clearInterval(timer);
        };
    }, [active]);

    useEffect(() => {
        if (!request || !active) return;
        const {cursor} = request;
        const controller = new AbortController();
        const {signal} = controller;

        async function loadHistory() {
            try {
                const result = await api.history(token, username, cursor, signal);
                if (signal.aborted) return;

                setPage((previous) => mergeHistory(previous, result, cursor));
                setError('');
                const status = document.visibilityState === 'visible' ? 'read' : 'delivered';
                const received = result.items.filter((item) => item.direction === 'incoming' &&
                    item.status !== 'read' && (status === 'read' || item.status !== 'delivered'));
                if (received.length) {
                    await api.markReceipts(token, received.map((item) => item.message_id), status, signal);
                }
            } catch (failure) {
                if (signal.aborted) return;
                if (failure instanceof ApiError) {
                    if (failure.status === 401) {
                        expire();
                        return;
                    }
                    if (failure.status === 403) {
                        setError('У вас нет доступа к этому диалогу.');
                        return;
                    }
                }
                setError(failure instanceof Error ? failure.message : 'Не удалось загрузить историю.');
            } finally {
                if (!signal.aborted) setRequest(null);
            }
        }

        void loadHistory();
        return () => controller.abort();
    }, [active, expire, request, token, username]);

    function load(cursor: string | null) {
        setError('');
        setRequest({cursor});
    }

    const serverMessages = page?.items ?? [];
    const serverIds = new Set(serverMessages.map((item) => item.message_id));
    const messages = [...sent.filter((item) => !serverIds.has(item.message_id)), ...serverMessages];

    return <section className="card activity conversation-enter" aria-labelledby="conversation-title">
        <div className="conversation-heading">
            <h2 id="conversation-title">Диалог с {username}</h2>
            <button type="button" className="secondary" disabled={request !== null}
                    onClick={() => load(null)}>Обновить</button>
        </div>
        {request && !request.background && <p className="muted" role="status">Загружаем историю…</p>}
        {error && <p className="error" role="alert">{error}</p>}
        {page && !messages.length && <p className="muted">Сообщений пока нет.</p>}
        {messages.length > 0 && <ul className="message-list">
            {messages.map((item) => <li key={item.message_id} data-direction={item.direction}>
                <div className="message-heading">
                    <strong>{item.direction === 'outgoing' ? 'Вы' : username}</strong>
                    <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString('ru-RU', {
                        dateStyle: 'short', timeStyle: 'short',
                    })}</time>
                </div>
                <p>{item.message}</p>
                <div className="message-meta">
                    <small>{cipherNames[item.encrypt_type]}</small>
                    {item.direction === 'outgoing' && <small>{statusLabels[item.status ?? 'stored']}</small>}
                </div>
            </li>)}
        </ul>}
        {page?.next_cursor && <button type="button" className="secondary" disabled={request !== null}
                                     onClick={() => load(page.next_cursor)}>Загрузить ещё</button>}
    </section>;
}
