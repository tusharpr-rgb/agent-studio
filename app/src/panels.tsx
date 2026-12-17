import { useEffect, useState } from 'react';
import { api } from './api';

export interface Ctx {
  state: any; setState: (s: any) => void; session: any; models: any[]; model: string; setModel: (m: string) => void;
  open: (path: string, line?: number) => void; openSession: (id: string) => void; newSession: () => void;
  form: (f: any) => void; fail: (e: any) => void; toast: (t: string) => void; refresh: number; bump: () => void;
  showDiff: (title: string, path: string, before: string, after: string) => void; loadModels: () => void;
  openProject: () => void; newProject: () => void;
}

function useData<T>(path: string, deps: any[], fail: (e: any) => void, initial: T): [T, () => void] {
  const [data, set] = useState<T>(initial);
  const load = () => { api(path).then(set).catch(fail); };
  useEffect(load, deps);
  return [data, load];
}

export function Projects({ c }: { c: Ctx }) {
  return (<>
    <button onClick={c.newProject}>New project</button>
    <button onClick={c.openProject}>Open folder</button>
    <h4>Recent</h4>
    {c.state.settings.recent_projects.map((p: string) => (
      <button key={p} className={'item' + (p === c.state.project ? ' active' : '')} title={p}
        onClick={() => api('/api/project/open', { path: p }).then(c.setState).catch(c.fail)}>{p.split(/[\\/]/).pop()}<small>{p}</small></button>))}
  </>);
}

function Node({ item, c, depth }: { item: any; c: Ctx; depth: number }) {
  const [children, set] = useState<any[] | null>(null);
  const load = () => api(`/api/tree?path=${encodeURIComponent(item.path)}`).then(set).catch(c.fail);
  useEffect(() => { if (children) load(); }, [c.refresh]);
  return (<>
    <button className="tree" style={{ paddingLeft: 8 + depth * 12 }} disabled={item.secret} title={item.secret ? 'Protected secret file' : item.path}
      onClick={() => (item.dir ? (children ? set(null) : load()) : c.open(item.path))}>
      {item.dir ? (children ? '▾ ' : '▸ ') : ''}{item.secret ? '🔒 ' : ''}{item.name}
    </button>
    {children?.map((ch) => <Node key={ch.path} item={ch} c={c} depth={depth + 1} />)}
  </>);
}

export function Explorer({ c }: { c: Ctx }) {
  const [items] = useData<any[]>('/api/tree', [c.state.project, c.refresh], c.fail, []);
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<any[] | null>(null);
  if (!c.state.project) return <><p className="muted">No project open.</p><button onClick={c.openProject}>Open folder</button></>;
  return (<>
    <form onSubmit={(e) => { e.preventDefault(); q ? api(`/api/search?q=${encodeURIComponent(q)}`).then(setHits).catch(c.fail) : setHits(null); }}>
      <input placeholder="Search project (Enter)" value={q} onChange={(e) => { setQ(e.target.value); if (!e.target.value) setHits(null); }} />
    </form>
    <button onClick={() => c.form({ title: 'New file', submit: 'Create', fields: [{ key: 'path', label: 'Path inside the project' }], onSubmit: async (v: any) => { await api('/api/file', { path: v.path, content: '' }, 'PUT'); c.bump(); c.open(v.path); } })}>New file</button>
    {hits ? (hits.length ? hits.map((h, i) => <button key={i} className="item" onClick={() => c.open(h.path, h.line)}>{h.path}:{h.line}<small>{h.text}</small></button>) : <p className="muted">No matches.</p>)
      : items.map((i) => <Node key={i.path} item={i} c={c} depth={0} />)}
  </>);
}

export function Sessions({ c }: { c: Ctx }) {
  const [items, load] = useData<any[]>('/api/sessions', [c.state.project, c.refresh, c.session?.id], c.fail, []);
  return (<>
    <button onClick={c.newSession}>New session</button>
    {items.map((s) => (
      <div key={s.id} className="row">
        <button className={'item grow' + (s.id === c.session?.id ? ' active' : '')} onClick={() => c.openSession(s.id)}>
          {s.busy ? '● ' : ''}{s.title}<small>{s.mode} · {new Date(s.updated * 1000).toLocaleString()}</small></button>
        <button className="ghost" title="Delete session" onClick={() => c.form({ title: 'Delete session?', submit: 'Delete', fields: [], note: s.title, onSubmit: async () => { await api(`/api/sessions/${s.id}`, undefined, 'DELETE'); load(); if (s.id === c.session?.id) c.newSession(); } })}>✕</button>
      </div>))}
  </>);
}

export function Models({ c }: { c: Ctx }) {
  const primary = c.state.settings.default_provider;
  const [provider, setProvider] = useState<string>(primary);
  const [list, setList] = useState<any[]>([]);
  const chain: any[] = c.state.fallbacks;
  const load = () => api(`/api/models?provider=${provider}`).then(setList).catch((e) => { setList([]); c.fail(e); });
  useEffect(() => { load(); }, [provider, c.models]);
  const save = (items: any[]) => api('/api/fallbacks', { items }, 'PUT').then(c.setState).catch(c.fail);
  const name = (id: string) => c.state.providers.find((p: any) => p.id === id)?.name || id;
  const use = async (m: string) => {
    if (provider !== primary) c.setState(await api('/api/settings', { default_provider: provider }, 'PUT'));
    c.setModel(m);
  };
  const test = async (m: string) => {
    c.toast(`Testing whether ${m} can read images…`);
    try { const r = await api('/api/vision', { provider, model: m }); c.toast(`${m}: ${r.vision ? 'can read images' : 'cannot read images'}`); load(); c.loadModels(); } catch (e) { c.fail(e); }
  };
  return (<>
    <h4>Fallback order</h4>
    <small>1. {c.model || 'choose a model'} ({name(primary)})</small>
    {chain.map((f, i) => (
      <div key={f.provider + f.model} className="card row"><span className="grow">{i + 2}. {f.model}<small>{name(f.provider)}</small></span>
        <button className="ghost" title="Move up" disabled={!i} onClick={() => { const next = [...chain]; [next[i - 1], next[i]] = [next[i], next[i - 1]]; save(next); }}>↑</button>
        <button className="ghost" title="Remove" onClick={() => save(chain.filter((_, x) => x !== i))}>✕</button></div>))}
    {!chain.length && <p className="muted">No fallbacks yet. Use “+ Fallback” below.</p>}
    <h4>Models</h4>
    <select value={provider} onChange={(e) => setProvider(e.target.value)} aria-label="Provider">{c.state.providers.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
    <button onClick={load}>Refresh model list</button>
    {!list.length && <p className="muted">No models. Check the provider, its key, and that it is running.</p>}
    {list.map((m) => (
      <div key={m.id} className="card">
        <button className={'item' + (m.id === c.model && provider === primary ? ' active' : '')} onClick={() => use(m.id).catch(c.fail)}>{m.id}
          <small>{m.vision === true ? 'Vision: yes' : m.vision === false ? 'Vision: no' : 'Vision: not tested'}</small></button>
        <div className="row"><button onClick={() => save([...chain, { provider, model: m.id }])}>+ Fallback</button><button onClick={() => test(m.id)}>Test vision</button></div>
      </div>))}
  </>);
}

const PRESETS = [['AI Gateway (LiteLLM)', 'http://127.0.0.1:4000/v1'], ['OpenRouter', 'https://openrouter.ai/api/v1'], ['OpenAI', 'https://api.openai.com/v1'],
  ['Google Gemini', 'https://generativelanguage.googleapis.com/v1beta/openai'], ['Groq', 'https://api.groq.com/openai/v1'], ['Ollama (local)', 'http://127.0.0.1:11434/v1'], ['Custom', '']];

export function Providers({ c }: { c: Ctx }) {
  const lines = (t: string) => t.split('\n').map((l) => l.trim()).filter(Boolean);
  const edit = (p: any) => c.form({
    title: p.id ? `Provider: ${p.name}` : 'Add API provider', submit: 'Save',
    note: 'Any OpenAI-compatible API. Keys go to Windows Credential Manager and are never shown again. Each extra key you save is a backup for the earlier ones.',
    fields: [{ key: 'name', label: 'Name', value: p.name }, { key: 'base_url', label: 'Base URL', value: p.base_url, placeholder: 'https://host/v1' },
      { key: 'key', label: p.keys ? `Add backup API key (${p.keys} saved)` : 'API key (optional for local)', type: 'password' },
      { key: 'models', label: 'Extra model names, one per line (optional)', type: 'textarea', value: (p.models || []).join('\n') },
      { key: 'headers', label: 'Extra non-secret headers, "Name: value" per line (optional)', type: 'textarea', value: Object.entries(p.headers || {}).map(([k, v]) => `${k}: ${v}`).join('\n') },
      { key: 'timeout', label: 'Timeout in seconds', type: 'number', value: String(p.timeout || 180) }],
    onSubmit: async (v: any) => {
      const headers = Object.fromEntries(lines(v.headers).map((l) => [l.split(':')[0].trim(), l.slice(l.indexOf(':') + 1).trim()]));
      c.setState(await api('/api/providers', { ...v, id: p.id, models: lines(v.models), headers, timeout: Number(v.timeout) }));
      c.loadModels();
    },
  });
  return (<>
    <h4>Add provider</h4>
    <div className="row wrap">{PRESETS.map(([name, url]) => <button key={name} onClick={() => edit({ name: name === 'Custom' ? '' : name, base_url: url })}>{name}</button>)}</div>
    <h4>Your providers</h4>
    {c.state.providers.map((p: any) => (
      <div key={p.id} className="card">
        <b>{p.name}</b><small>{p.base_url}</small><small>{p.keys ? `${p.keys} API key(s)` : 'No API key'}</small>
        <div className="row wrap">
          <button disabled={p.id === c.state.settings.default_provider} onClick={() => api('/api/settings', { default_provider: p.id, default_model: '' }, 'PUT').then((s) => { c.setState(s); c.setModel(''); }).catch(c.fail)}>{p.id === c.state.settings.default_provider ? 'In use' : 'Use'}</button>
          <button onClick={() => edit(p)}>Edit / add key</button>
          {!!p.keys && <button onClick={() => api(`/api/providers/${p.id}/keys`, undefined, 'DELETE').then(c.setState).catch(c.fail)}>Remove keys</button>}
          {p.id !== 'gateway' && <button onClick={() => api(`/api/providers/${p.id}`, undefined, 'DELETE').then(c.setState).catch(c.fail)}>Delete</button>}
        </div>
      </div>))}
  </>);
}

export function Memory({ c }: { c: Ctx }) {
  const [items, load] = useData<any[]>('/api/memory', [c.state.project, c.refresh], c.fail, []);
  return (<>
    <p className="muted">Notes the agent reads for this project.</p>
    <button onClick={() => c.form({ title: 'Add memory note', submit: 'Save', fields: [{ key: 'note', label: 'Note', type: 'textarea' }], onSubmit: async (v: any) => { await api('/api/memory', v); load(); } })}>Add note</button>
    {items.map((m) => <div key={m.id} className="card row"><span className="grow">{m.note}</span><button className="ghost" onClick={() => api(`/api/memory/${m.id}`, undefined, 'DELETE').then(load).catch(c.fail)}>✕</button></div>)}
  </>);
}

export function Automation({ c }: { c: Ctx }) {
  const [items, load] = useData<any[]>('/api/automations', [c.state.project], c.fail, []);
  const add = () => c.form({
    title: 'New automation', submit: 'Save', note: 'Runs while Agent Studio is open, with the default model. It still asks for your approval.',
    fields: [{ key: 'name', label: 'Name' }, { key: 'prompt', label: 'Task for the agent', type: 'textarea' }, { key: 'mode', label: 'Mode', type: 'select', options: ['coding', 'design', 'fullstack'] }, { key: 'every_minutes', label: 'Repeat every N minutes (0 = manual only)', type: 'number', value: '0' }],
    onSubmit: async (v: any) => { await api('/api/automations', v); load(); },
  });
  return (<>
    <button onClick={add}>New automation</button>
    {items.map((a) => (
      <div key={a.id} className="card"><b>{a.name}</b><small>{a.every_minutes ? `Every ${a.every_minutes} min` : 'Manual'}</small>
        <div className="row">
          <button onClick={() => api(`/api/automations/${a.id}/run`, {}).then((r) => r.session && c.openSession(r.session)).catch(c.fail)}>Run now</button>
          <button onClick={() => api(`/api/automations/${a.id}`, undefined, 'DELETE').then(load).catch(c.fail)}>Delete</button>
        </div>
      </div>))}
  </>);
}

export function Git({ c }: { c: Ctx }) {
  const [status, load] = useData<any>('/api/git/status', [c.state.project, c.refresh], c.fail, { repo: false, files: [] });
  if (!c.state.project) return <p className="muted">No project open.</p>;
  if (!status.repo) return <><p className="muted">Not a git repository.</p><button onClick={() => api('/api/git/init', {}).then(load).catch(c.fail)}>Initialise git</button></>;
  return (<>
    <p className="muted">Branch {status.branch}</p>
    <div className="row"><button onClick={load}>Refresh</button>
      <button disabled={!status.files.length} onClick={() => c.form({ title: 'Commit all changes', submit: 'Commit', note: 'Secret files are left out automatically.', fields: [{ key: 'message', label: 'Message' }], onSubmit: async (v: any) => { c.toast((await api('/api/git/commit', v)).output.split('\n')[0]); load(); } })}>Commit</button></div>
    {status.files.map((f: any) => <button key={f.path} className="tree" onClick={() => api(`/api/git/diff?path=${encodeURIComponent(f.path)}`).then((d) => c.showDiff('Git diff', f.path, d.before, d.after)).catch(c.fail)}><b>{f.status}</b> {f.path}</button>)}
  </>);
}

export function Computer({ c, setMode }: { c: Ctx; setMode: (m: string) => void }) {
  const [shot, set] = useState<any>(null);
  return (<>
    <p>In <b>Computer Control</b> mode the agent sees your screen and uses the mouse and keyboard. Each step needs approval.</p>
    <p className="muted">Stop any time: Ctrl+Alt+S, or push the mouse into a screen corner. Screenshots go to your model provider, so close private windows first.</p>
    <button className="primary" onClick={() => setMode('computer')}>Switch to Computer Control mode</button>
    <button onClick={() => api('/api/computer/screenshot', {}).then(set).catch(c.fail)}>Test screenshot</button>
    {shot && <><img className="thumb" src={shot.image} alt="Screen" /><small>{shot.windows.length} open windows detected</small></>}
  </>);
}

export function Usage({ c }: { c: Ctx }) {
  const [usage, a] = useData<any[]>('/api/usage', [c.refresh], c.fail, []);
  const [logs, b] = useData<any[]>('/api/logs', [c.refresh], c.fail, []);
  return (<>
    <button onClick={() => { a(); b(); }}>Refresh</button>
    <h4>Token usage</h4>
    {usage.length ? <table><thead><tr><th>Model</th><th>Calls</th><th>In</th><th>Out</th></tr></thead>
      <tbody>{usage.map((u) => <tr key={u.model}><td>{u.model}</td><td>{u.calls}</td><td>{u.prompt}</td><td>{u.completion}</td></tr>)}</tbody></table> : <p className="muted">No model calls yet.</p>}
    <h4>Approvals and errors</h4>
    {logs.map((l, i) => <div key={i} className="log"><small>{new Date(l.ts * 1000).toLocaleTimeString()} {l.level}</small>{l.message}</div>)}
  </>);
}
