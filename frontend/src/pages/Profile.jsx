import { useState } from 'react';
import { api } from '../api';

const list = (s) =>
  s.split(',').map((x) => x.trim()).filter(Boolean);

export default function Profile({ profile, onProfile, goto }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const [draft, setDraft] = useState(profile);

  const upload = async (file) => {
    if (!file) return;
    setBusy(true);
    setError('');
    setSaved(false);
    try {
      const p = await api.uploadProfile(file);
      setDraft(p);
      onProfile(p);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    setError('');
    try {
      const p = await api.saveProfile(draft);
      onProfile(p);
      setDraft(p);
      setSaved(true);
    } catch (e) {
      setError(e.message);
    }
  };

  const set = (k, v) => {
    setSaved(false);
    setDraft({ ...draft, [k]: v });
  };

  return (
    <div className="page narrow">
      <h1>{profile ? 'My profile' : 'Add your background'}</h1>
      <p className="muted">
        Upload your CV (PDF or text). A local open-source model extracts only what is written in it.
        Your CV is processed on this machine and never leaves it.
      </p>

      <label className={'dropzone' + (busy ? ' busy' : '')}>
        <input type="file" accept=".pdf,.txt" hidden onChange={(e) => upload(e.target.files[0])} />
        {busy ? 'Reading your CV… this can take a minute' : 'Click to upload your CV'}
      </label>
      {error && <div className="error">{error}</div>}

      {draft && (
        <div className="card form">
          <h3>What we understood (edit anything that's wrong)</h3>
          <div className="grid2">
            <Field label="Name" value={draft.name || ''} onChange={(v) => set('name', v)} />
            <Field label="College" value={draft.college || ''} onChange={(v) => set('college', v)} />
            <Field label="Degree" value={draft.degree || ''} onChange={(v) => set('degree', v)} />
            <Field
              label="Graduation year"
              value={draft.grad_year ?? ''}
              onChange={(v) => set('grad_year', v ? Number(v) || null : null)}
            />
          </div>
          <Field
            label="Skills (comma separated)"
            value={(draft.skills || []).join(', ')}
            onChange={(v) => set('skills', list(v))}
          />
          <Field
            label="Interests (comma separated)"
            value={(draft.interests || []).join(', ')}
            onChange={(v) => set('interests', list(v))}
          />
          <Field
            label="Past companies (comma separated)"
            value={(draft.past_companies || []).join(', ')}
            onChange={(v) => set('past_companies', list(v))}
          />
          {(draft.projects || []).length > 0 && (
            <div>
              <div className="label">Projects</div>
              {draft.projects.map((p, i) => (
                <div key={i} className="project">
                  <b>{p.title}</b>
                  <div className="muted small">{p.summary}</div>
                </div>
              ))}
            </div>
          )}
          <div className="row">
            <button className="btn primary" onClick={save}>Save profile</button>
            {saved && <span className="ok">Saved</span>}
            {saved && (
              <button className="btn" onClick={() => goto('people')}>
                See my matches →
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function Field({ label, value, onChange }) {
  return (
    <label className="field">
      <span className="label">{label}</span>
      <input value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}
