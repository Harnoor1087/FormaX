import { useState } from 'react';
import App from './App.jsx';
import Home from './Home.jsx';
import Login from './Login.jsx';
import { logoutSession } from './api';

// Decides which screen to show: home -> login -> workspace (token stays in memory only).
export default function Root() {
  const [auth, setAuth] = useState(null);
  const [view, setView] = useState('home');

  function signIn(result) {
    if (typeof result === 'string') {
      setAuth({ accessToken: result, identity: null });
      return;
    }
    setAuth({
      accessToken: result?.access_token || '',
      identity: result?.identity || result?.session || null,
    });
  }

  async function signOut() {
    const token = auth?.accessToken || '';
    setAuth(null);
    setView('home');
    if (token) {
      await logoutSession(token);
    }
  }

  if (auth) {
    return (
      <App
        onLogout={signOut}
        initialToken={auth.accessToken}
        initialIdentity={auth.identity}
      />
    );
  }
  if (view === 'login') return <Login onSuccess={signIn} onBack={() => setView('home')} />;
  return <Home onSignIn={() => setView('login')} />;
}
