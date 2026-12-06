import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import * as api from './net/api';
import { createSocket, type GameSocket } from './net/socket';
import type { Character, User } from './types/game';

export type SearchState = { kind: 'idle' } | { kind: 'searching'; since: number } | { kind: 'matched' };

interface Session {
  status: 'checking' | 'logged-out' | 'logged-in';
  user: User | null;
  connected: boolean;
  characters: Character[];
  search: SearchState;
  notice: string | null;
  login: (username: string, password: string) => Promise<string | null>;
  register: (username: string, email: string, password: string) => Promise<string | null>;
  logout: () => Promise<void>;
  findMatch: (team: [string, string, string]) => void;
  cancelSearch: () => void;
  dismissNotice: () => void;
}

const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error('useSession outside <SessionProvider>');
  return session;
}

/** Until the new battle screen exists (Step 48), a match is played in the current one: same tab, same page id,
 * so the server hands this page's seat over at once (Step 41). */
function continueMatchInCurrentInterface() {
  window.location.assign('/');
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Session['status']>('checking');
  const [user, setUser] = useState<User | null>(null);
  const [connected, setConnected] = useState(false);
  const [characters, setCharacters] = useState<Character[]>([]);
  const [search, setSearch] = useState<SearchState>({ kind: 'idle' });
  const [notice, setNotice] = useState<string | null>(null);
  const socketRef = useRef<GameSocket | null>(null);

  const connect = useCallback(() => {
    socketRef.current?.disconnect();
    const socket = createSocket();
    socket.on('connect', () => setConnected(true));
    socket.on('disconnect', () => setConnected(false));
    socket.on('character-list', setCharacters);
    socket.on('auth-required', () => {
      setStatus('logged-out');
      setUser(null);
    });
    socket.on('search-cancelled', () => setSearch({ kind: 'idle' }));
    socket.on('game-start', () => {
      setSearch({ kind: 'matched' });
      continueMatchInCurrentInterface();
    });
    socket.on('error-msg', (text) => {
      setNotice(text);
      setSearch((s) => (s.kind === 'searching' ? { kind: 'idle' } : s));
    });
    socket.connect();
    socketRef.current = socket;
  }, []);

  useEffect(() => {
    let cancelled = false;
    api.currentUser().then((me) => {
      if (cancelled) return;
      setUser(me);
      setStatus(me ? 'logged-in' : 'logged-out');
      if (me) connect();
    });
    return () => {
      cancelled = true;
      socketRef.current?.disconnect();
    };
  }, [connect]);

  const signIn = useCallback(
    (result: api.AuthResult) => {
      if (!result.user) return result.error ?? 'Something went wrong. Please try again.';
      setUser(result.user);
      setStatus('logged-in');
      connect();
      return null;
    },
    [connect],
  );

  const value = useMemo<Session>(
    () => ({
      status,
      user,
      connected,
      characters,
      search,
      notice,
      login: async (username, password) => signIn(await api.login(username, password)),
      register: async (username, email, password) => signIn(await api.register(username, email, password)),
      logout: async () => {
        await api.logout();
        socketRef.current?.disconnect();
        setUser(null);
        setCharacters([]);
        setSearch({ kind: 'idle' });
        setStatus('logged-out');
      },
      findMatch: (team) => {
        setNotice(null);
        setSearch({ kind: 'searching', since: Date.now() });
        socketRef.current?.emit('find-match', team);
      },
      cancelSearch: () => socketRef.current?.emit('cancel-search'),
      dismissNotice: () => setNotice(null),
    }),
    [status, user, connected, characters, search, notice, signIn],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
