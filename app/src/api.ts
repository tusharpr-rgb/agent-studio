declare global { interface Window { native?: any } }

let cfg: { base: string; token: string };

export async function init() {
  if (window.native) cfg = await window.native.config();
  else { const q = new URLSearchParams(location.search); cfg = { base: q.get('base')!, token: q.get('token')! }; } // UI tests only
}

export async function api<T = any>(path: string, body?: any, method?: string): Promise<T> {
  const r = await fetch(cfg.base + path, {
    method: method || (body === undefined ? 'GET' : 'POST'),
    headers: { 'x-agent-token': cfg.token, ...(body === undefined ? {} : { 'content-type': 'application/json' }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${r.status})`);
  return data as T;
}

export const socket = (path: string) => new WebSocket(`${cfg.base.replace('http', 'ws')}${path}?token=${cfg.token}`);
