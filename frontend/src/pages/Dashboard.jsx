import { useEffect, useState } from 'react';
import { api } from '../api';

export default function Dashboard({ profile, goto }) {
  const [t, setT] = useState(null);
  useEffect(() => {
    api.tracker().then(setT).catch(() => setT({}));
  }, []);

  const n = (k) => (t && t[k] ? t[k].length : 0);
  const drafts = (t && t.draft) || [];
  const sent = n('contacted') + n('replied') + n('meeting_set') + n('completed');

  return (
    <div className="page">
      <h1>Welcome{profile && profile.name ? `, ${profile.name.split(' ')[0]}` : ''}</h1>
      <div className="grid3">
        <div className="card">
          <h3>Ready to review <span className="pill">{drafts.length}</span></h3>
          {drafts.length === 0 && <p className="muted">No drafts yet. Pick people to draft emails for.</p>}
          {drafts.slice(0, 4).map((d) => (
            <div key={d.id} className="list-row">
              <b>{d.founder_name || `${d.startup_name} team`}</b>
              <span className="muted"> · {d.startup_name}</span>
            </div>
          ))}
          <div className="row">
            <button className="btn primary" onClick={() => goto(drafts.length ? 'messages' : 'people')}>
              {drafts.length ? 'Review drafts' : 'Find people'}
            </button>
          </div>
        </div>
        <div className="card">
          <h3>Outreach so far</h3>
          <div className="big">{sent}</div>
          <p className="muted">emails you've marked as sent</p>
          <div className="bar"><div className="bar-fill" style={{ width: Math.min(100, sent * 3) + '%' }} /></div>
        </div>
        <div className="card">
          <h3>Pipeline</h3>
          {[['contacted', 'Contacted'], ['replied', 'Replied'], ['meeting_set', 'Meeting set'], ['completed', 'Completed']].map(
            ([k, label]) => (
              <div key={k} className="list-row between">
                <span>{label}</span>
                <b>{n(k)}</b>
              </div>
            ),
          )}
          <div className="row">
            <button className="btn" onClick={() => goto('pipeline')}>Open pipeline</button>
          </div>
        </div>
      </div>
    </div>
  );
}
