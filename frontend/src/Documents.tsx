import {useEffect, useRef, useState} from 'react';
import {api, ApiError} from './api';
import type {DocumentPage, DocumentSummary} from './api';

type Props = {token: string; admin?: boolean; expire: () => void};
type Query = {owner: string; cursor: string | null};

function downloadFile(file: Blob, name: string) {
    const url = URL.createObjectURL(file);
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function Documents({token, admin = false, expire}: Props) {
    const [owner, setOwner] = useState('');
    const [appliedOwner, setAppliedOwner] = useState('');
    const [query, setQuery] = useState<Query | null>({owner: '', cursor: null});
    const [page, setPage] = useState<DocumentPage | null>(null);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [busy, setBusy] = useState('');
    const action = useRef<AbortController | null>(null);

    useEffect(() => () => action.current?.abort(), []);

    useEffect(() => {
        if (!query) return;
        const controller = new AbortController();
        const {signal} = controller;
        api.documents(token, admin, query.owner, query.cursor, signal).then((result) => {
            if (signal.aborted) return;
            setPage((previous) => ({
                items: query.cursor && previous ? [...previous.items, ...result.items] : result.items,
                next_cursor: result.next_cursor,
            }));
            setAppliedOwner(query.owner);
        }).catch((failure: unknown) => {
            if (signal.aborted) return;
            if (failure instanceof ApiError && failure.status === 401) {
                expire();
                return;
            }
            setError(failure instanceof Error ? failure.message : 'Не удалось загрузить список PDF.');
        }).finally(() => {
            if (!signal.aborted) setQuery(null);
        });
        return () => controller.abort();
    }, [admin, expire, query, token]);

    async function run(name: string, operation: (signal: AbortSignal) => Promise<void>) {
        if (action.current) return;
        const controller = new AbortController();
        const {signal} = controller;
        action.current = controller;
        setBusy(name);
        setError('');
        setNotice('');
        try {
            await operation(signal);
        } catch (failure) {
            if (signal.aborted) return;
            if (failure instanceof ApiError && failure.status === 401) {
                expire();
                return;
            }
            setError(failure instanceof Error ? failure.message : 'Операция с PDF не удалась.');
        } finally {
            action.current = null;
            if (!signal.aborted) setBusy('');
        }
    }

    function create() {
        void run('create', async (signal) => {
            const result = await api.createDocument(token, signal);
            if (signal.aborted) return;
            setNotice(`PDF подписан. Сообщений в отчёте — ${result.message_count}.`);
            setQuery({owner: '', cursor: null});
        });
    }

    function download(item: DocumentSummary) {
        void run(item.document_id, async (signal) => {
            const file = await api.downloadDocument(token, admin, item.document_id, signal);
            if (!signal.aborted) downloadFile(file, `harp-${item.document_id}.pdf`);
        });
    }

    return <section className="card users-card admin-messages screen-enter" aria-labelledby="document-title">
        <h1 id="document-title" className="page-title">{admin ? 'PDF пользователей' : 'Мои PDF'}</h1>
        {admin
            ? <form className="users-toolbar" onSubmit={(event) => {
                event.preventDefault();
                setError('');
                setPage(null);
                setQuery({owner: owner.trim(), cursor: null});
            }}>
                <label htmlFor="document-owner">Ник владельца</label>
                <div className="search">
                    <input id="document-owner" value={owner} maxLength={64} placeholder="Все владельцы"
                           onChange={(event) => setOwner(event.target.value)} />
                    <button className="secondary" disabled={query !== null}>Найти</button>
                </div>
            </form>
            : <div className="document-actions">
                <button className="primary" type="button" disabled={!!busy || query !== null}
                        aria-busy={busy === 'create'} onClick={create}>
                    {busy === 'create' ? 'Готовим и подписываем PDF…' : 'Сформировать и подписать PDF'}
                </button>
                <button className="secondary" type="button" disabled={!!busy} onClick={() => {
                    void run('certificate', async (signal) => {
                        const file = await api.signingCertificate(token, signal);
                        if (!signal.aborted) downloadFile(file, 'harp-signing-cert.pem');
                    });
                }}>Скачать сертификат Harp</button>
              </div>}
        {query && <p className="muted" role="status">Загружаем файлы…</p>}
        {notice && <p className="notice" role="status">{notice}</p>}
        {error && <p className="error" role="alert">{error}</p>}
        {page?.items.length === 0 && <p className="muted">PDF пока нет.</p>}
        {!!page?.items.length && <div className="table-scroll">
            <table>
                <thead><tr>{admin && <th>Владелец</th>}<th>Создан</th><th>Сообщений</th><th>Документ</th></tr></thead>
                <tbody>{page.items.map((item) => <tr key={item.document_id}>
                    {admin && <td>{item.owner}</td>}
                    <td><time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString('ru-RU')}</time></td>
                    <td>{item.message_count}</td>
                    <td><button className="secondary" type="button" disabled={!!busy}
                                aria-busy={busy === item.document_id} onClick={() => download(item)}>Скачать PDF</button></td>
                </tr>)}</tbody>
            </table>
        </div>}
        {page?.next_cursor && <button className="secondary" type="button" disabled={query !== null}
            onClick={() => {
                setError('');
                setQuery({owner: appliedOwner, cursor: page.next_cursor});
            }}>Загрузить ещё</button>}
    </section>;
}
