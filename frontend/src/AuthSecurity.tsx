import { useState } from 'react';
import type { FormEvent } from 'react';
import { api } from './api';
import type { AuthChallenge } from './api';
import { usePasskey } from './webauthn';

function errorMessage(error: unknown) {
  if (error instanceof DOMException && error.name === 'NotAllowedError') {
    return 'Проверка ключа отменена или истекло время ожидания.';
  }
  return error instanceof Error ? error.message : 'Не удалось выполнить запрос.';
}

export function MfaStep({ challenge, onComplete, onCancel }: {
  challenge: AuthChallenge;
  onComplete: (token: string) => Promise<void>;
  onCancel: () => void;
}) {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const credential = await usePasskey(challenge);
      const result = await api.completeAuth({ flow_token: challenge.flow_token, code, credential });
      await onComplete(result.access_token);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return <section className="card auth">
    <h1>{challenge.step === 'enroll' ? 'Настройка входа' : 'Подтверждение входа'}</h1>
    {challenge.step === 'enroll' && <div className="security-info">
      <p>Добавьте аккаунт в приложение TOTP, используя этот ключ.</p>
      <code className="totp-secret">{challenge.totp_secret}</code>
      {challenge.totp_uri && <a href={challenge.totp_uri}>Открыть в приложении</a>}
      <p>Затем введите код и зарегистрируйте ключ доступа на устройстве.</p>
    </div>}
    <form onSubmit={submit}>
      <label>Код из приложения<input value={code} onChange={(event) => setCode(event.target.value)}
        inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" minLength={6} maxLength={6} required /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Проверяем…' : 'Подтвердить ключом доступа'}</button>
      <button className="secondary" type="button" disabled={busy} onClick={onCancel}>Начать вход заново</button>
    </form>
  </section>;
}

export function ForgotPassword({ onBack }: { onBack: () => void }) {
  const [email, setEmail] = useState('');
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setStatus('');
    try {
      await api.forgotPassword(email);
      setStatus('Если аккаунт существует, на почту отправлена ссылка для смены пароля.');
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return <section className="card auth">
    <h1>Восстановление пароля</h1>
    <form onSubmit={submit}>
      <label>Почта аккаунта<input type="email" autoComplete="email" value={email}
        onChange={(event) => setEmail(event.target.value)} required /></label>
      {status && <p className="notice" role="status">{status}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Отправляем…' : 'Получить ссылку'}</button>
      <button className="secondary" type="button" disabled={busy} onClick={onBack}>Ко входу</button>
    </form>
  </section>;
}

export function ResetPassword({ token, onBack }: { token: string; onBack: () => void }) {
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const password = String(data.get('password'));
    if (password !== data.get('confirm')) {
      setError('Пароли не совпадают.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await api.resetPassword(token, password);
      setDone(true);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return <section className="card auth">
    <h1>Новый пароль</h1>
    {done ? <p className="notice" role="status">Пароль изменён. Войдите с новым паролем.</p> :
      <form onSubmit={submit}>
        <label>Новый пароль<input name="password" type="password" autoComplete="new-password" minLength={8} maxLength={256} required /></label>
        <label>Повторите пароль<input name="confirm" type="password" autoComplete="new-password" minLength={8} maxLength={256} required /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Сохраняем…' : 'Сменить пароль'}</button>
      </form>}
    <button className="secondary" type="button" disabled={busy} onClick={onBack}>Ко входу</button>
  </section>;
}
