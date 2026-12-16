import {useEffect, useState} from 'react';
import {api, ApiError} from './api';
import type {ConversationSummary} from './api';

type Props = {
    token: string;
    selected?: string;
    active: boolean;
    disabled: boolean;
    sentCount: number;
    select: (username: string) => void;
    expire: () => void;
};

export function ConversationList({token, selected, active, disabled, sentCount, select, expire}: Props) {
    const [items, setItems] = useState<ConversationSummary[] | null>(null);
    const [error, setError] = useState('');

    useEffect(() => {
        if (!active) return;
        const controller = new AbortController();
        const {signal} = controller;
        let pending = false;

        async function refresh() {
            if (pending || document.visibilityState === 'hidden') return;
            pending = true;
            try {
                const result = await api.conversations(token, signal);
                if (signal.aborted) return;
                setItems(result);
                setError('');
            } catch (failure) {
                if (signal.aborted) return;
                if (failure instanceof ApiError && failure.status === 401) {
                    expire();
                    return;
                }
                setError(failure instanceof Error ? failure.message : 'Не удалось загрузить диалоги.');
            } finally {
                pending = false;
            }
        }

        void refresh();
        document.addEventListener('visibilitychange', refresh);
        const timer = window.setInterval(refresh, 5000);
        return () => {
            controller.abort();
            window.clearInterval(timer);
            document.removeEventListener('visibilitychange', refresh);
        };
    }, [active, expire, sentCount, token]);

    return <section className="card conversation-list" aria-labelledby="conversations-title">
        <h2 id="conversations-title">Диалоги</h2>
        {error && <p className="error" role="alert">{error}</p>}
        {!items && !error && <p className="muted" role="status">Загружаем диалоги…</p>}
        {items?.length === 0 && <p className="muted">Диалогов пока нет.</p>}
        {!!items?.length && <ul>
            {items.map((item) => <li key={item.username}>
                <button type="button" className="secondary" aria-pressed={selected === item.username}
                        disabled={disabled} onClick={() => select(item.username)}>
                    <span className="avatar" aria-hidden="true">{Array.from(item.username)[0]?.toUpperCase()}</span>
                    <span className="dialog-name">{item.username}</span>
                    {item.unread_count > 0 && <span className="unread" aria-label={`Непрочитанных: ${item.unread_count}`}>
                        {item.unread_count}
                    </span>}
                </button>
            </li>)}
        </ul>}
    </section>;
}
