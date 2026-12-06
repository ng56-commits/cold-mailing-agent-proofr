import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';

const CATS = ['All', 'AI/ML', 'GenAI/LLM', 'SaaS', 'DevTools/Infra', 'AI Automation'];

export default function People({ matches, setMatches, goto }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [foundersById, setFoundersById] = useState({});
  const [cat, setCat] = useState('All');
  const [hiring, setHiring] = useState(false);
  const [q, setQ] = useState('');
  const [picked, setPicked] = useState({});
  const [open, setOpen] = useState(null);
  const [progress, setProgress] = useState('');

  useEffect(() => {
    api.founders().then((fs) => setFoundersById(Object.fromEntries(fs.map((f) => [f.id, f])))).catch(() => {});
  }, []);

  useEffect(() => {
    if (matches) return;
    setLoading(true);
    setError('');
    api
      .matches(40)
      .then(setMatches)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [matches, setMatches]);

  const rows = useMemo(() => {
    if (!matches) return [];
    return matches.filter((m) => {
      if (cat !== 'All' && m.startup.category !== cat) return false;
      if (hiring && !m.startup.is_hiring) return false;
      const hay = (m.startup.name + ' ' + (m.startup.one_liner || '') + ' ' + m.founders.map((f) => f.name).join(' ')).toLowerCase();
      return !q || hay.includes(q.toLowerCase());
    });
  }, [matches, cat, hiring, q]);

  const selected = rows.filter((m) => picked[m.startup.id]);

  const draftFor = async (items) => {
    setError('');
    try {
      for (let i = 0; i < items.length; i++) {
        setProgress(`Drafting ${i + 1} of ${items.length}… (a local model, so ~20 seconds each)`);
        await api.createDraft(items[i].startup_id, items[i].founder_id);
      }
      setProgress('');
      goto('messages');
    } catch (e) {
      setProgress('');
      setError(e.message);
    }
  };

  const draftSelected = () =>
    draftFor(selected.map((m) => ({ startup_id: m.startup.id, founder_id: m.founders[0]?.id })));

  return (
    <div className="page wide">
      <div className="between">
        <div>
          <h1>People</h1>
          <p className="muted">
            {matches ? `${matches.length} startups ranked for you` : 'Ranking startups for you…'}
          </p>
        </div>
        <button className="btn primary" disabled={!selected.length || !!progress} onClick={draftSelected}>
          Draft emails for selected ({selected.length})
        </button>
      </div>

      <div className="filters">
        <input className="search" placeholder="Search startups or founders" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={cat} onChange={(e) => setCat(e.target.value)}>
          {CATS.map((c) => <option key={c}>{c}</option>)}
        </select>
        <label className="check">
          <input type="checkbox" checked={hiring} onChange={(e) => setHiring(e.target.checked)} /> Hiring now
        </label>
      </div>

      {progress && <div className="notice">{progress}</div>}
      {error && <div className="error">{error}</div>}
      {loading && <div className="notice">Ranking startups against your profile. The first run can take a minute or two.</div>}

      {matches && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th />
                <th>#</th>
                <th>Startup</th>
                <th>Category</th>
                <th>Founder</th>
                <th>City</th>
                <th>Why they match</th>
                <th>Score</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.startup.id} onClick={() => setOpen(m)} className={open && open.startup.id === m.startup.id ? 'sel' : ''}>
                  <td onClick={(e) => e.stopPropagation()}>
                    <input
                      type="checkbox"
                      checked={!!picked[m.startup.id]}
                      onChange={(e) => setPicked({ ...picked, [m.startup.id]: e.target.checked })}
                    />
                  </td>
                  <td>{m.rank}</td>
                  <td>
                    <b>{m.startup.name}</b>
                    <div className="muted small clamp">{m.startup.one_liner}</div>
                  </td>
                  <td><span className="tag">{m.startup.category}</span></td>
                  <td>{m.founders.length ? m.founders.map((f) => f.name).join(', ') : <span className="muted">not added</span>}</td>
                  <td className="muted small">{(m.startup.city || '').split(',')[0]}</td>
                  <td>
                    {m.reasons.slice(0, 3).map((r, i) => (
                      <span key={i} className={'chip' + (r === 'Hiring now' ? ' green' : '')}>{r}</span>
                    ))}
                  </td>
                  <td><b>{Math.round(m.score)}</b></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {open && (
        <aside className="drawer">
          <button className="close" onClick={() => setOpen(null)}>×</button>
          <h2>{open.startup.name}</h2>
          <p>{open.startup.one_liner}</p>
          <div className="muted small">
            {open.startup.category} · {open.startup.city}
            {open.startup.team_size ? ` · ${open.startup.team_size} people` : ''}
            {open.startup.is_hiring ? ' · Hiring' : ''}
          </div>
          {open.startup.website && (
            <a href={open.startup.website.split('?')[0]} target="_blank" rel="noreferrer">
              {open.startup.website.split('?')[0]}
            </a>
          )}
          <h3>Why they match</h3>
          {open.reasons.map((r, i) => <div key={i} className="chip block">{r}</div>)}
          <h3>Founders</h3>
          {open.founders.length === 0 && <p className="muted">Founder details are not in the database yet.</p>}
          {open.founders.map((f) => {
            const full = foundersById[f.id] || {};
            return (
              <div key={f.id} className="card inner">
                <b>{f.name}</b> <span className="muted">· {f.role}</span>
                {f.college && <div className="small">Studied at {f.college}</div>}
                {f.past_companies && f.past_companies.length > 0 && (
                  <div className="small">Previously: {f.past_companies.join(', ')}</div>
                )}
                {full.bio_text && <p className="small muted">{full.bio_text}</p>}
                {full.bio_source_url && (
                  <a className="small" href={full.bio_source_url} target="_blank" rel="noreferrer">Source</a>
                )}
                <div className="row">
                  <button className="btn primary" disabled={!!progress}
                    onClick={() => draftFor([{ startup_id: open.startup.id, founder_id: f.id }])}>
                    Draft email to {f.name.split(' ')[0]}
                  </button>
                </div>
              </div>
            );
          })}
          {open.founders.length === 0 && (
            <button className="btn" disabled={!!progress}
              onClick={() => draftFor([{ startup_id: open.startup.id, founder_id: null }])}>
              Draft email to the team
            </button>
          )}
        </aside>
      )}
    </div>
  );
}
