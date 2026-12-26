import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router';
import * as api from './net/api';
import { createSocket, type GameSocket } from './net/socket';
import { describeEvents, floatsFor, type Float } from './game/events';
import type { Character, GameView, KiType, Role, User } from './types/game';

export type SearchState = { kind: 'idle' } | { kind: 'searching'; since: number } | { kind: 'matched' };

export interface Match {
  roomId: string;
  role: Role;
  state: GameView | null;
  receivedAt: number;          // when `state` arrived (the countdown runs from turn_seconds_left at that moment)
  log: LogLine[];
  eventsId: number;            // the last turn whose battle events are in the log (each turn is shown once)
  floats: { id: number; list: Float[] } | null;   // what floats over the portraits after that turn
}

// 'event' = a server message (counter-trap, game over), 'battle' = a turn's battle events, 'error' = a refused action.
export interface LogLine { id: number; text: string; kind: 'event' | 'error' | 'battle'; actor?: 'me' | 'enemy' | 'none' }

interface Session {
  status: 'checking' | 'logged-out' | 'logged-in';
  user: User | null;
  connected: boolean;
  characters: Character[];
  search: SearchState;
  notice: string | null;
  match: Match | null;
  lastTeam: string[];
  login: (username: string, password: string) => Promise<string | null>;
  register: (username: string, email: string, password: string) => Promise<string | null>;
  logout: () => Promise<void>;
  findMatch: (team: [string, string, string]) => void;
  cancelSearch: () => void;
  dismissNotice: () => void;
  queueSkill: (charId: string, skillId: string, targetPlayerKey: Role, targetIndex: number) => void;
  cancelSkill: (charId: string) => void;
  commitTurn: (payment: KiType[]) => void;
  surrender: () => void;
  leaveMatch: () => void;
}

const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error('useSession outside <SessionProvider>');
  return session;
}

let nextLogId = 1;
const MAX_LOG = 60;

export function SessionProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [status, setStatus] = useState<Session['status']>('checking');
  const [user, setUser] = useState<User | null>(null);
  const [connected, setConnected] = useState(false);
  const [characters, setCharacters] = useState<Character[]>([]);
  const [search, setSearch] = useState<SearchState>({ kind: 'idle' });
  const [notice, setNotice] = useState<string | null>(null);
  const [match, setMatch] = useState<Match | null>(null);
  const [lastTeam, setLastTeam] = useState<string[]>([]);
  const socketRef = useRef<GameSocket | null>(null);
  const matchRef = useRef<Match | null>(null);
  matchRef.current = match;
  const pathRef = useRef(location.pathname);
  pathRef.current = location.pathname;
  // useNavigate's function changes with every page change: anything that depends on it would be re-created, and the
  // game connection with it (that dropped and re-opened the connection on every lobby -> battle move). Use the ref.
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;

  const addLog = useCallback((text: string, kind: 'event' | 'error') => {
    setMatch((m) => (m ? { ...m, log: [...m.log, { id: nextLogId++, text, kind }].slice(-MAX_LOG) } : m));
  }, []);

  const connect = useCallback(() => {
    socketRef.current?.disconnect();
    const socket = createSocket();
    socket.on('connect', () => setConnected(true));
    socket.on('disconnect', () => setConnected(false));
    socket.on('character-list', (list) => {
      setCharacters(list);
      // The server sends the roster first and, if this account is in a match, game-start right after it (same
      // handler). A page opened at /battle without a match goes back to the lobby.
      window.setTimeout(() => {
        if (!matchRef.current && pathRef.current === '/battle') navigateRef.current('/lobby', { replace: true });
      }, 800);
    });
    socket.on('auth-required', () => {
      setStatus('logged-out');
      setUser(null);
    });
    socket.on('search-cancelled', () => setSearch({ kind: 'idle' }));
    socket.on('game-start', ({ roomId, role }) => {
      setSearch({ kind: 'idle' });
      setNotice(null);
      // A reconnect sends game-start again for the same match: keep its log.
      setMatch((m) => (m && m.roomId === roomId ? { ...m, role }
        : { roomId, role, state: null, receivedAt: Date.now(), log: [], eventsId: 0, floats: null }));
      navigateRef.current('/battle');
    });
    socket.on('update-state', (state) =>
      setMatch((m) => {
        if (!m || m.roomId !== state.roomId) return m;
        const next = { ...m, state, receivedAt: Date.now() };
        const events = state.events;
        if (events && events.id !== m.eventsId) {   // a new turn (a repeat, e.g. after the opponent's reload, is skipped)
          const lines: LogLine[] = describeEvents(state, m.role, events.list)
            .map((e) => ({ id: nextLogId++, text: e.text, kind: 'battle', actor: e.actor }));
          next.log = [...m.log, ...lines].slice(-MAX_LOG);
          next.eventsId = events.id;
          next.floats = { id: events.id, list: floatsFor(events.list) };
        }
        return next;
      }),
    );
    socket.on('message', (text) => addLog(text, 'event'));
    socket.on('error-msg', (text) => {
      if (matchRef.current) {
        addLog(text, 'error');
      } else {
        setNotice(text);
        setSearch((s) => (s.kind === 'searching' ? { kind: 'idle' } : s));
      }
    });
    socket.connect();
    socketRef.current = socket;
  }, [addLog]);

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
      match,
      lastTeam,
      login: async (username, password) => signIn(await api.login(username, password)),
      register: async (username, email, password) => signIn(await api.register(username, email, password)),
      logout: async () => {
        await api.logout();
        socketRef.current?.disconnect();
        setUser(null);
        setCharacters([]);
        setSearch({ kind: 'idle' });
        setMatch(null);
        setStatus('logged-out');
      },
      findMatch: (team) => {
        setNotice(null);
        setLastTeam(team);
        setSearch({ kind: 'searching', since: Date.now() });
        socketRef.current?.emit('find-match', team);
      },
      cancelSearch: () => socketRef.current?.emit('cancel-search'),
      dismissNotice: () => setNotice(null),
      queueSkill: (charId, skillId, targetPlayerKey, targetIndex) =>
        socketRef.current?.emit('queue-skill', { charId, skillId, targetPlayerKey, targetIndex }),
      cancelSkill: (charId) => socketRef.current?.emit('cancel-skill', { charId }),
      commitTurn: (payment) => socketRef.current?.emit('commit-turn', { paymentList: payment }),
      surrender: () => socketRef.current?.emit('surrender'),
      leaveMatch: () => {
        setMatch(null);
        api.currentUser().then((me) => me && setUser(me));   // the result changed the stats
        navigateRef.current('/lobby');
      },
    }),
    [status, user, connected, characters, search, notice, match, lastTeam, signIn],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
