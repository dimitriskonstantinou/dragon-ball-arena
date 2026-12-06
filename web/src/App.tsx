import { BrowserRouter, Navigate, Route, Routes } from 'react-router';
import { AuthPage } from './features/auth/AuthPage';
import { BattlePage } from './features/battle/BattlePage';
import { LobbyPage } from './features/lobby/LobbyPage';
import { SessionProvider, useSession } from './session';

function Screens() {
  const { status } = useSession();
  if (status === 'checking') return <p className="loading" role="status">Loading...</p>;
  const loggedIn = status === 'logged-in';
  return (
    <Routes>
      <Route path="/login" element={loggedIn ? <Navigate to="/lobby" replace /> : <AuthPage mode="login" />} />
      <Route path="/register" element={loggedIn ? <Navigate to="/lobby" replace /> : <AuthPage mode="register" />} />
      <Route path="/lobby" element={loggedIn ? <LobbyPage /> : <Navigate to="/login" replace />} />
      <Route path="/battle" element={loggedIn ? <BattlePage /> : <Navigate to="/login" replace />} />
      <Route path="*" element={<Navigate to={loggedIn ? '/lobby' : '/login'} replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter basename="/next">
      <SessionProvider>
        <Screens />
      </SessionProvider>
    </BrowserRouter>
  );
}
