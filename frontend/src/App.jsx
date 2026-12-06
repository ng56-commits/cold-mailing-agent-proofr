import { useEffect, useState } from 'react';
import { api } from './api';
import Profile from './pages/Profile.jsx';
import Dashboard from './pages/Dashboard.jsx';
import People from './pages/People.jsx';
import Messages from './pages/Messages.jsx';
import Pipeline from './pages/Pipeline.jsx';

const NAV = [
  ['dashboard', 'Dashboard'],
  ['people', 'People'],
  ['messages', 'Messages'],
  ['pipeline', 'Pipeline'],
  ['profile', 'My profile'],
];

export default function App() {
  const [page, setPage] = useState('dashboard');
  const [profile, setProfile] = useState(undefined); // undefined = loading, null = none yet
  const [matches, setMatches] = useState(null); // cached ranking, shared across pages

  useEffect(() => {
    api.getProfile().then(setProfile).catch(() => setProfile(null));
  }, []);

  useEffect(() => {
    if (profile === null) setPage('profile');
  }, [profile]);

  if (profile === undefined) return <div className="center muted">Loading…</div>;

  const onProfile = (p) => {
    setProfile(p);
    setMatches(null); // a new profile means a new ranking
  };

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="logo">
          <span className="logo-mark" /> Coldstart
        </div>
        <nav>
          {NAV.map(([key, label]) => (
            <button
              key={key}
              className={'nav-item' + (page === key ? ' active' : '')}
              disabled={profile === null && key !== 'profile'}
              onClick={() => setPage(key)}
            >
              {label}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          Emails are never sent to founders from this tool. You review, then send yourself.
        </div>
      </aside>
      <main className="main">
        {page === 'profile' && <Profile profile={profile} onProfile={onProfile} goto={setPage} />}
        {page === 'dashboard' && <Dashboard profile={profile} goto={setPage} />}
        {page === 'people' && <People matches={matches} setMatches={setMatches} goto={setPage} />}
        {page === 'messages' && <Messages goto={setPage} />}
        {page === 'pipeline' && <Pipeline />}
      </main>
    </div>
  );
}
