import { useState, type FormEvent } from 'react';
import { Link } from 'react-router';
import { useSession } from '../../session';

/** Login and registration: real forms, so Enter submits and password managers work. */
export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const session = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (name: string) => String(form.get(name) ?? '');
    setBusy(true);
    setError(null);
    const problem =
      mode === 'login'
        ? await session.login(field('username').trim(), field('password'))
        : await session.register(field('username').trim(), field('email').trim(), field('password'));
    setBusy(false);
    setError(problem);
  }

  return (
    <main className="auth">
      <h1 className="brand">Dragon Ball Arena</h1>
      <form className="panel auth-form" onSubmit={submit} aria-labelledby="auth-title">
        <h2 id="auth-title">{mode === 'login' ? 'Log in' : 'Create an account'}</h2>
        <label>
          Username
          <input name="username" autoComplete="username" required minLength={3} maxLength={20}
                 pattern="[A-Za-z0-9_\-]+" title="3-20 letters, digits, _ or -" />
        </label>
        {mode === 'register' && (
          <label>
            Email
            <input name="email" type="email" autoComplete="email" required maxLength={255} />
          </label>
        )}
        <label>
          Password
          <input name="password" type="password" required minLength={6}
                 autoComplete={mode === 'login' ? 'current-password' : 'new-password'} />
        </label>
        <p className="form-error" role="alert">{error}</p>
        <button className="primary" type="submit" disabled={busy}>
          {busy ? 'Please wait...' : mode === 'login' ? 'Log in' : 'Create account'}
        </button>
        <p className="switch">
          {mode === 'login' ? (
            <>No account yet? <Link to="/register">Create one</Link></>
          ) : (
            <>Already have an account? <Link to="/login">Log in</Link></>
          )}
        </p>
      </form>
    </main>
  );
}
