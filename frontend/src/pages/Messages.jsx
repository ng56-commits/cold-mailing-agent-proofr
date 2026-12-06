import { useEffect, useState } from 'react';
import { api } from '../api';

export default function Messages({ goto }) {
  const [drafts, setDrafts] = useState(null);
  const [sel, setSel] = useState(null);
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [founders, setFounders] = useState({});
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  const load = async (keepId) => {
    const ds = await api.drafts();
    setDrafts(ds);
    const next = ds.find((d) => d.id === keepId) || ds[0] || null;
    pick(next);
  };

  const pick = (d) => {
    setSel(d);
    setSubject(d ? d.subject : '');
    setBody(d ? d.body : '');
    setMsg('');
    setError('');
  };

  useEffect(() => {
    load().catch((e) => setError(e.message));
    api.founders().then((fs) => setFounders(Object.fromEntries(fs.map((f) => [f.id, f])))).catch(() => {});
  }, []);

  const guard = async (fn, ok) => {
    setError('');
    setMsg('');
    try {
      await fn();
      if (ok) setMsg(ok);
    } catch (e) {
      setError(e.message);
    }
  };

  const save = () => guard(async () => { await api.saveDraft(sel.id, subject, body); await load(sel.id); }, 'Saved');
  const testSend = () =>
    guard(async () => {
      await api.saveDraft(sel.id, subject, body);
      const r = await api.testSend(sel.id);
      setMsg(`Test email sent to ${r.sent_to}`);
    });
  const markSent = () =>
    guard(async () => {
      await api.saveDraft(sel.id, subject, body);
      await api.setStatus(sel.id, 'contacted');
      await load();
    });
  const remove = () => guard(async () => { await api.deleteDraft(sel.id); await load(); });
  const copy = () => guard(async () => { await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`); }, 'Copied to clipboard');

  if (drafts === null) return <div className="page"><p className="muted">Loading drafts…</p></div>;
  if (drafts.length === 0)
    return (
      <div className="page">
        <h1>Messages</h1>
        <p className="muted">No drafts to review. Pick people and draft emails first.</p>
        <button className="btn primary" onClick={() => goto('people')}>Find people</button>
      </div>
    );

  const f = sel && sel.founder_id ? founders[sel.founder_id] : null;

  return (
    <div className="page wide">
      <h1>Messages <span className="pill">{drafts.length}</span></h1>
      <div className="msg-layout">
        <div className="msg-list">
          {drafts.map((d) => (
            <button key={d.id} className={'msg-item' + (sel && sel.id === d.id ? ' active' : '')} onClick={() => pick(d)}>
              <b>{d.founder_name || `${d.startup_name} team`}</b>
              <div className="muted small">{d.startup_name}</div>
            </button>
          ))}
        </div>

        {sel && (
          <>
            <div className="card editor">
              <label className="label">Subject</label>
              <input className="subject" value={subject} onChange={(e) => setSubject(e.target.value)} />
              <label className="label">Email</label>
              <textarea value={body} onChange={(e) => setBody(e.target.value)} rows={14} />
              <div className="row wrap">
                <button className="btn" onClick={save}>Save</button>
                <button className="btn" onClick={copy}>Copy</button>
                <button className="btn" onClick={testSend}>Send test to myself</button>
                <button className="btn primary" onClick={markSent}>I sent it → track</button>
                <button className="btn danger" onClick={remove}>Delete</button>
              </div>
              {msg && <div className="ok">{msg}</div>}
              {error && <div className="error">{error}</div>}
              <p className="muted small">
                This tool never emails founders. Send it yourself from your own inbox, then mark it as sent to track replies.
              </p>
            </div>

            <div className="side">
              <div className="card">
                <h3>{sel.founder_name || `${sel.startup_name} team`}</h3>
                {f ? (
                  <>
                    <div className="muted">{f.role} · {sel.startup_name}</div>
                    {f.college && <div className="small">Studied at {f.college}</div>}
                    {f.past_companies && f.past_companies.length > 0 && (
                      <div className="small">Previously: {f.past_companies.join(', ')}</div>
                    )}
                  </>
                ) : (
                  <div className="muted">{sel.startup_name}</div>
                )}
              </div>
              <div className="card">
                <h3>Why this email is true</h3>
                <span className={'badge ' + (sel.source === 'llm' ? 'blue' : 'grey')}>
                  {sel.source === 'llm' ? 'AI draft, fact-checked' : 'Safe template'}
                </span>
                <p className="muted small">
                  Every name and number in the draft was checked against these facts. Anything not listed was blocked.
                </p>
                <ul className="facts">
                  {(sel.facts || []).map((fact, i) => <li key={i}>{fact}</li>)}
                </ul>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
