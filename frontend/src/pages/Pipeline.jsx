import { useEffect, useState } from 'react';
import { api } from '../api';

const COLS = [
  ['contacted', 'Contacted', 'Waiting for a response'],
  ['replied', 'Replied', 'Ready for your next move'],
  ['meeting_set', 'Meeting set', 'Upcoming conversations'],
  ['completed', 'Completed', 'Chats you have had'],
];

export default function Pipeline() {
  const [t, setT] = useState(null);
  const [error, setError] = useState('');

  const load = () => api.tracker().then(setT).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const move = async (item, dir) => {
    const order = COLS.map((c) => c[0]);
    const next = order[order.indexOf(item.status) + dir];
    if (!next) return;
    try {
      await api.setStatus(item.id, next);
      await load();
    } catch (e) {
      setError(e.message);
    }
  };

  if (!t) return <div className="page"><p className="muted">Loading…</p></div>;
  const total = COLS.reduce((n, [k]) => n + (t[k] || []).length, 0);

  return (
    <div className="page wide">
      <h1>Pipeline</h1>
      {error && <div className="error">{error}</div>}
      {total === 0 && <p className="muted">Nothing tracked yet. Mark a draft as sent and it appears here.</p>}
      <div className="kanban">
        {COLS.map(([key, title, sub], ci) => (
          <div key={key} className="col">
            <div className="col-head">
              <b>{title}</b> <span className="pill">{(t[key] || []).length}</span>
              <div className="muted small">{sub}</div>
            </div>
            {(t[key] || []).map((it) => (
              <div key={it.id} className="card kcard">
                <b>{it.founder_name || `${it.startup_name} team`}</b>
                <div className="muted small">{it.startup_name}</div>
                <div className="row">
                  <button className="btn tiny" disabled={ci === 0} onClick={() => move(it, -1)}>←</button>
                  <button className="btn tiny" disabled={ci === COLS.length - 1} onClick={() => move(it, 1)}>→</button>
                </div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
