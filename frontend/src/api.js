// Thin wrapper around the FastAPI backend. Errors carry the server's message.
async function req(method, url, body, isForm = false) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    if (isForm) opts.body = body;
    else {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
  }
  const r = await fetch(url, opts);
  if (!r.ok) {
    let msg = r.statusText || 'Request failed';
    try {
      const j = await r.json();
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* body was not JSON */
    }
    const e = new Error(msg);
    e.status = r.status;
    throw e;
  }
  return r.json();
}

export const api = {
  getProfile: () => req('GET', '/api/profile'),
  uploadProfile: (file) => {
    const fd = new FormData();
    fd.append('file', file);
    return req('POST', '/api/profile/upload', fd, true);
  },
  saveProfile: (p) => req('PUT', '/api/profile', p),
  matches: (limit = 30) => req('POST', `/api/matches?limit=${limit}`),
  founders: () => req('GET', '/api/founders'),
  createDraft: (startup_id, founder_id) =>
    req('POST', '/api/drafts', { startup_id, founder_id: founder_id ?? null }),
  drafts: () => req('GET', '/api/drafts'),
  saveDraft: (id, subject, body) => req('PUT', `/api/drafts/${id}`, { subject, body }),
  deleteDraft: (id) => req('DELETE', `/api/drafts/${id}`),
  testSend: (id) => req('POST', `/api/drafts/${id}/test-send`),
  setStatus: (id, status) => req('PUT', `/api/outreach/${id}/status`, { status }),
  tracker: () => req('GET', '/api/tracker'),
};
