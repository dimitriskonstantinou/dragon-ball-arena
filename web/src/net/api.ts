import type { User } from '../types/game';

export interface AuthResult {
  user?: User;
  error?: string;
}

/** The logged-in account, or null (the server answers 401 when nobody is logged in). */
export async function currentUser(): Promise<User | null> {
  const response = await fetch('/api/me', { credentials: 'same-origin' });
  return response.ok ? ((await response.json()) as User) : null;
}

async function post(path: string, body: object): Promise<AuthResult> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  } catch {
    return { error: "Can't reach the server. Check your connection and try again." };
  }
  const data = (await response.json().catch(() => ({}))) as Partial<User> & { error?: string };
  if (response.ok) return { user: data as User };
  return { error: data.error || `Something went wrong (${response.status}). Please try again.` };
}

export const login = (username: string, password: string) => post('/api/login', { username, password });
export const register = (username: string, email: string, password: string) =>
  post('/api/register', { username, email, password });

export async function logout(): Promise<void> {
  await fetch('/api/logout', { method: 'POST', credentials: 'same-origin' }).catch(() => undefined);
}
