import { useEffect, useRef, useState } from 'react';
import { api, socket } from './api';
import { AgentPanel, ApprovalModal, MODES } from './agent';
import { CodeEditor, DiffView } from './editors';
import * as P from './panels';
import { Terminal } from './terminal';
import { FormModal, Markdown, Modal } from './ui';

const SIDE: [string, string, string][] = [['projects', '🗂', 'Projects'], ['explorer', '📄', 'Files'], ['sessions', '💬', 'Sessions'], ['models', '🧠', 'Models'], ['providers', '🔑', 'Providers'],
  ['memory', '📌', 'Memory'], ['automation', '⏱', 'Automate'], ['git', '⎇', 'Git'], ['terminal', '⌨', 'Terminal'], ['browser', '🌐', 'Browser'], ['computer', '🖥', 'Computer'], ['usage', '📊', 'Usage'], ['settings', '⚙', 'Settings']];
const BOTTOM = ['Terminal', 'Problems', 'Tests', 'Build', 'Git changes', 'Logs'];

interface Tab { id: string; kind: 'file' | 'image' | 'diff' | 'preview' | 'doc'; title: string; path?: string; content?: string; saved?: string; src?: string; before?: string; after?: string; line?: number }

const saved = (k: string, d: number) => { try { return Number(localStorage.getItem(k)) || d; } catch { return d; } };

function Splitter({ axis, value, set, sign, name }: { axis: 'x' | 'y'; value: number; set: (n: number) => void; sign: number; name: string }) {
  const down = (e: React.PointerEvent) => {
    const start = axis === 'x' ? e.clientX : e.clientY;
    const el = e.currentTarget as HTMLElement;
    el.setPointerCapture(e.pointerId);
    el.onpointermove = (m: PointerEvent) => {
      const next = Math.max(140, Math.min(800, value + sign * ((axis === 'x' ? m.clientX : m.clientY) - start)));
      set(next);
      try { localStorage.setItem(name, String(next)); } catch { /* optional */ }
    };
    el.onpointerup = () => { el.onpointermove = null; };
  };
  return <div className={'splitter ' + axis} onPointerDown={down} />;
}

export default function App() {
  const [state, setState] = useState<any>(null);
  const [side, setSide] = useState<string>('explorer');
  const [show, setShow] = useState({ side: true, agent: true, bottom: true });
  const [width, setWidth] = useState(() => saved('side', 250));
  const [agentWidth, setAgentWidth] = useState(() => saved('agent', 380));
  const [height, setHeight] = useState(() => saved('bottom', 230));
  const [bottom, setBottom] = useState('Terminal');
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [active, setActive] = useState('');
  const [session, setSession] = useState<any>(null);
  const [status, setStatus] = useState({ state: 'idle', activity: '' });
  const [approvals, setApprovals] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [model, setModelState] = useState('');
  const [mode, setMode] = useState('coding');
  const [images, setImages] = useState<any[]>([]);
  const [selection, setSelection] = useState<any>(null);
  const [problems, setProblems] = useState<any[]>([]);
  const [output, setOutput] = useState<Record<string, string>>({ test: '', build: '', command: '' });
  const [modal, setModal] = useState<any>(null);
  const [toast, setToast] = useState<{ text: string; error?: boolean } | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [palette, setPalette] = useState<string | null>(null);
  const [files, setFiles] = useState<string[]>([]);
  const sessionId = useRef('');
  const tabsRef = useRef(tabs);
  tabsRef.current = tabs;

  const notify = (text: string, error = false) => setToast({ text, error });
  const fail = (e: any) => { notify(e.message || String(e), true); };
  const bump = () => setRefresh((n) => n + 1);
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(null), toast.error ? 9000 : 4000); return () => clearTimeout(t); }, [toast]);

  const provider = state?.settings.default_provider;
  const loadModels = () => { api(`/api/models?provider=${provider}`).then((list) => {
    setModels(list);
    // keep the saved choice; otherwise the CLI agent's default, otherwise the first model
    setModelState((current) => {
      if (current) return current;
      const picked = (list.find((m: any) => m.id === 'gemini-3.1-flash-lite-preview') || list[0])?.id || '';
      if (picked) api('/api/settings', { default_model: picked }, 'PUT').then(setState).catch(fail); // automations need it saved
      return picked;
    });
  }).catch((e) => { setModels([]); fail(e); }); };
  const setModel = (m: string) => { setModelState(m); if (m) api('/api/settings', { default_model: m }, 'PUT').then(setState).catch(fail); };
  const theme = state?.settings.theme || 'dark';

  useEffect(() => { api('/api/state').then((s) => { setState(s); setModelState(s.settings.default_model); }).catch(fail); }, []);
  useEffect(() => { if (provider) loadModels(); }, [provider]);
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);

  // ---- project switch
  const project = state?.project;
  useEffect(() => {
    if (!state) return;
    setTabs([]); setActive(''); setProblems([]); setSelection(null);
    api('/api/sessions').then((l) => (l.length ? openSession(l[0].id) : newSession())).catch(fail);
  }, [project, !!state]);

  // ---- sessions
  const openSession = async (id: string) => {
    sessionId.current = id;
    try {
      const s = await api(`/api/sessions/${id}`);
      setSession(s); setMode(s.mode); setApprovals(s.approvals);
      setStatus({ state: s.busy ? 'running' : 'idle', activity: '' });
    } catch (e) { fail(e); }
  };
  const newSession = () => { api('/api/sessions', { mode, model }).then((s) => openSession(s.id)).catch(fail); };

  // ---- files and tabs
  const upsert = (tab: Tab) => { setTabs((t) => (t.some((x) => x.id === tab.id) ? t.map((x) => (x.id === tab.id ? { ...x, ...tab } : x)) : [...t, tab])); setActive(tab.id); };
  const open = async (path: string, line?: number) => {
    const id = 'f:' + path;
    const title = path.split('/').pop()!;
    if (tabsRef.current.some((t) => t.id === id)) { setTabs((t) => t.map((x) => (x.id === id ? { ...x, line } : x))); setActive(id); return; }
    try {
      if (/\.(png|jpe?g|webp|gif)$/i.test(path)) upsert({ id, kind: 'image', title, src: (await api(`/api/image?path=${encodeURIComponent(path)}`)).url });
      else { const f = await api(`/api/file?path=${encodeURIComponent(path)}`); upsert({ id, kind: 'file', title, path, content: f.content, saved: f.content, line }); }
    } catch (e) { fail(e); }
  };
  const save = async (tab: Tab) => {
    try { await api('/api/file', { path: tab.path, content: tab.content }, 'PUT'); setTabs((t) => t.map((x) => (x.id === tab.id ? { ...x, saved: tab.content } : x))); notify('Saved ' + tab.title); bump(); } catch (e) { fail(e); }
  };
  const drop = (id: string) => { setTabs((t) => { const rest = t.filter((x) => x.id !== id); if (id === active) setActive(rest[rest.length - 1]?.id || ''); return rest; }); setSelection(null); };
  const close = (tab: Tab) => {
    if (tab.kind === 'file' && tab.content !== tab.saved) setModal({ title: 'Unsaved changes', submit: 'Discard changes', fields: [], note: `${tab.title} has unsaved edits.`, onSubmit: async () => drop(tab.id) });
    else drop(tab.id);
  };
  const showDiff = (title: string, path: string, before: string, after: string) => upsert({ id: 'd:' + path, kind: 'diff', title: `${title}: ${path.split('/').pop()}`, path, before, after });
  const openPreview = () => upsert({ id: 'preview', kind: 'preview', title: 'Browser' });
  const previewImage = (label: string, src: string) => setModal({ image: true, label, src });

  // ---- live events
  const handle = useRef<(e: any) => void>(() => {});
  handle.current = (e: any) => {
    if (e.type === 'output') { setOutput((o) => ({ ...o, [e.channel]: ((o[e.channel] || '') + e.text).slice(-40000) })); return; }
    if (e.type === 'problem') setProblems((p) => [...p.slice(-200), e]);
    if (e.type === 'command_done') {
      if (e.code) setProblems((p) => [...p, { source: e.kind, message: `Command failed (${e.code}): ${e.command}` }]);
      if (e.kind === 'test') { setBottom('Tests'); notify(e.code ? 'Tests failed' : 'Tests passed', !!e.code); }
    }
    if (e.type === 'file_changed') {
      bump();
      const tab = tabsRef.current.find((t) => t.id === 'f:' + e.path);
      if (tab && tab.content !== tab.saved) notify(`${e.path} was changed by the agent. Your unsaved edits are kept.`, true);
      else if (tab) setTabs((t) => t.map((x) => (x.id === tab.id ? { ...x, content: e.after, saved: e.after } : x)));
    }
    if (e.session !== sessionId.current) {
      if (e.type === 'approval') { window.native?.attention(); openSession(e.session); } // never hide a permission request
      return;
    }
    if (e.type === 'status') { setStatus({ state: e.state, activity: '' }); if (e.state === 'idle') { setApprovals([]); bump(); window.native?.attention(); } return; }
    if (e.type === 'activity') { setStatus((s) => ({ ...s, activity: e.text })); return; }
    if (e.type === 'approval') { setApprovals((a) => [...a, e.request]); window.native?.attention(); return; }
    if (e.type === 'computer_action') { setStatus((s) => ({ ...s, activity: e.description })); window.native?.computerAction(e.description); }
    if (e.type === 'approval_done') setApprovals((a) => a.filter((x) => x.id !== e.id));
    if (e.type === 'tool' && e.state === 'running') setStatus((s) => ({ ...s, activity: `${e.name} ${e.detail}` }));
    if (e.type === 'need_vision') setModal({ vision: true });
    setSession((s: any) => (s ? { ...s, events: [...s.events, e], plan: e.type === 'plan' ? e.steps : s.plan } : s));
  };
  useEffect(() => {
    let ws: WebSocket; let closed = false;
    const connect = () => {
      ws = socket('/ws/events');
      ws.onmessage = (m) => handle.current(JSON.parse(m.data));
      ws.onclose = () => { if (!closed) setTimeout(connect, 1000); };
    };
    connect();
    window.native?.onControl((a: string) => api(a === 'stop' ? '/api/stop-all' : `/api/sessions/${sessionId.current}/${a}`, {}).catch(fail));
    return () => { closed = true; ws.close(); };
  }, []);

  // ---- agent input
  const addImages = async (list: FileList | File[]) => {
    for (const file of Array.from(list)) {
      if (!/^image\/(png|jpeg|webp)$/.test(file.type)) { fail(new Error(`${file.name}: use PNG, JPG or WEBP.`)); continue; }
      const data = await new Promise<string>((res) => { const r = new FileReader(); r.onload = () => res(r.result as string); r.readAsDataURL(file); });
      try { const up = await api('/api/upload', { data }); setImages((i) => [...i, up]); } catch (e) { fail(e); }
    }
  };
  const slash = (text: string) => {
    const command = text.trim().toLowerCase();
    if (command === '/models' || command === '/model') { setShow((s) => ({ ...s, side: true })); setSide('models'); }
    else if (command === '/workspace') notify(project || 'No project open');
    else if (command === '/clear') newSession();
    else if (command === '/help') notify('Commands: /models /model /workspace /clear /help');
    else return false;
    return true;
  };
  const send = async (text: string, withSelection: boolean) => {
    if (slash(text)) return true;
    if (!model) { fail(new Error('Choose a model first.')); return false; }
    try {
      await api(`/api/sessions/${session.id}/send`, { text, mode, model, provider, images: images.map((i) => i.id), selection: withSelection ? selection : null });
      setImages([]); setStatus({ state: 'running', activity: '' }); return true;
    } catch (e) { fail(e); return false; }
  };

  // ---- dialogs
  const openProject = () => setModal({ title: 'Open project', submit: 'Open', note: 'The agent can only read and change files inside this folder.', fields: [{ key: 'path', label: 'Project folder', type: 'folder' }], onSubmit: async (v: any) => setState(await api('/api/project/open', v)) });
  const newProject = () => setModal({ title: 'New project', submit: 'Create', fields: [{ key: 'name', label: 'Project name' }, { key: 'parent', label: 'Create inside', type: 'folder' }], onSubmit: async (v: any) => setState(await api('/api/project/new', v)) });
  const settings = () => setModal({
    title: 'Settings', submit: 'Save',
    fields: [{ key: 'theme', label: 'Theme', type: 'select', options: ['dark', 'light'], value: theme },
      { key: 'review_edits', label: 'Review file edits before applying', type: 'select', options: ['yes', 'no'], value: state.settings.review_edits ? 'yes' : 'no' },
      { key: 'allow_delete', label: 'Let the agent delete files (still asks each time)', type: 'select', options: ['no', 'yes'], value: state.settings.allow_delete ? 'yes' : 'no' },
      { key: 'max_tokens', label: 'Maximum reply tokens (0 = provider default)', type: 'number', value: String(state.settings.max_tokens) },
      { key: 'max_steps', label: 'Maximum agent steps per request', type: 'number', value: String(state.settings.max_steps) },
      { key: 'command_timeout', label: 'Command timeout (seconds)', type: 'number', value: String(state.settings.command_timeout) }],
    note: 'Shortcuts: Ctrl+Shift+P commands · Ctrl+P files · Ctrl+S save · Ctrl+B sidebar · Ctrl+J bottom · Ctrl+Alt+B agent · Ctrl+` terminal · Ctrl+Alt+S stop agent',
    onSubmit: async (v: any) => setState(await api('/api/settings', { theme: v.theme, review_edits: v.review_edits === 'yes', allow_delete: v.allow_delete === 'yes', max_tokens: Number(v.max_tokens) || 0, max_steps: Number(v.max_steps) || 40, command_timeout: Number(v.command_timeout) || 300 }, 'PUT')),
  });
  const pick = (key: string) => {
    if (key === 'settings') return settings();
    if (key === 'terminal') { setShow((s) => ({ ...s, bottom: true })); setBottom('Terminal'); return; }
    if (key === 'browser') return openPreview();
    setShow((s) => ({ ...s, side: !(s.side && side === key) })); setSide(key);
  };
  const openPalette = (initial: string) => { setPalette(initial); api('/api/files').then(setFiles).catch(() => setFiles([])); };

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase();
      if (!(e.ctrlKey || e.metaKey)) return;
      if (e.shiftKey && k === 'p') openPalette('>');
      else if (!e.shiftKey && k === 'p') openPalette('');
      else if (e.altKey && k === 'b') setShow((s) => ({ ...s, agent: !s.agent }));
      else if (k === 'b') setShow((s) => ({ ...s, side: !s.side }));
      else if (k === 'j') setShow((s) => ({ ...s, bottom: !s.bottom }));
      else if (k === '`') { setShow((s) => ({ ...s, bottom: true })); setBottom('Terminal'); }
      else return;
      e.preventDefault(); e.stopPropagation();
    };
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  }, []);

  if (!state) return <div className="loading">Starting Agent Studio…</div>;

  const c: P.Ctx = { state, setState, session, models, model, setModel, open, openSession, newSession, form: setModal, fail, toast: notify, refresh, bump, showDiff, loadModels, openProject, newProject };
  const tab = tabs.find((t) => t.id === active);
  const Panel: any = { projects: P.Projects, explorer: P.Explorer, sessions: P.Sessions, models: P.Models, providers: P.Providers, memory: P.Memory, automation: P.Automation, git: P.Git, computer: P.Computer, usage: P.Usage }[side];
  const commands: [string, () => void][] = [
    ...SIDE.map(([k, , l]) => [`Open ${l}`, () => pick(k)] as [string, () => void]),
    ...MODES.map(([k, l]) => [`Mode: ${l}`, () => setMode(k)] as [string, () => void]),
    ['New project', newProject], ['Open project', openProject], ['New agent session', newSession], ['Task progress', () => setModal({ progress: true })], ['Settings: review edits, steps, timeout, theme', settings], ['Toggle theme', () => api('/api/settings', { theme: theme === 'dark' ? 'light' : 'dark' }, 'PUT').then(setState).catch(fail)],
    ['Open project documentation (README)', () => api('/api/file?path=README.md').then((f) => upsert({ id: 'doc', kind: 'doc', title: 'Documentation', content: f.content })).catch(fail)],
  ];
  const query = (palette || '').replace(/^>/, '').toLowerCase();
  const results: [string, () => void][] = palette === null ? [] : palette.startsWith('>')
    ? commands.filter(([l]) => l.toLowerCase().includes(query))
    : files.filter((f) => f.toLowerCase().includes(query)).slice(0, 30).map((f) => [f, () => open(f)]);
  const run = (fn: () => void) => { setPalette(null); fn(); };

  return (
    <div className="app">
      <div className="titlebar">
        <b>Agent Studio</b><span className="muted">{project || 'No project open'}</span>
        <button className="search" onClick={() => openPalette('>')}>Search commands and files (Ctrl+Shift+P)</button>
        <button className="ghost" title="Sidebar (Ctrl+B)" onClick={() => setShow({ ...show, side: !show.side })}>◧</button>
        <button className="ghost" title="Bottom panel (Ctrl+J)" onClick={() => setShow({ ...show, bottom: !show.bottom })}>⬓</button>
        <button className="ghost" title="Agent panel (Ctrl+Alt+B)" onClick={() => setShow({ ...show, agent: !show.agent })}>◨</button>
      </div>
      <div className="main">
        <nav className="activity">{SIDE.map(([k, icon, label]) => <button key={k} className={show.side && side === k ? 'active' : ''} onClick={() => pick(k)} title={label}><span>{icon}</span>{label}</button>)}</nav>
        {show.side && <><section className="side" style={{ width }}><h3>{SIDE.find((s) => s[0] === side)![2]}</h3><div className="scroll">{Panel && <Panel key={side + project} c={c} setMode={setMode} />}</div></section>
          <Splitter axis="x" value={width} set={setWidth} sign={1} name="side" /></>}
        <div className="center">
          <div className="tabs">{tabs.map((t) => (
            <div key={t.id} className={'tab' + (t.id === active ? ' active' : '')} onClick={() => setActive(t.id)}>
              {t.title}{t.kind === 'file' && t.content !== t.saved ? ' ●' : ''}
              <button className="ghost" aria-label={'Close ' + t.title} onClick={(e) => { e.stopPropagation(); close(t); }}>✕</button>
            </div>))}</div>
          <div className="workspace">
            {!tab && <div className="welcome"><h2>Agent Studio</h2><p>Open a project, pick a model, then tell the agent what to do.</p>
              <div className="row"><button className="primary" onClick={openProject}>Open project</button><button onClick={newProject}>New project</button></div></div>}
            {tab?.kind === 'file' && <>
              {/\.md$/i.test(tab.path!) && <button className="float" onClick={() => upsert({ id: 'doc', kind: 'doc', title: 'Documentation', content: tab.content })}>Preview</button>}
              <CodeEditor path={tab.path!} value={tab.content!} line={tab.line} theme={theme} onSelect={setSelection} onSave={() => save(tabsRef.current.find((t) => t.id === tab.id)!)}
                onChange={(v) => setTabs((t) => t.map((x) => (x.id === tab.id ? { ...x, content: v } : x)))} /></>}
            {tab?.kind === 'image' && <div className="center-image"><img src={tab.src} alt={tab.title} /></div>}
            {tab?.kind === 'diff' && <DiffView path={tab.path!} before={tab.before!} after={tab.after!} theme={theme} />}
            {tab?.kind === 'doc' && <div className="scroll pad"><Markdown text={tab.content!} /></div>}
            {/* kept mounted so the preview survives tab switches */}
            {tabs.some((t) => t.id === 'preview') && <Preview hidden={tab?.id !== 'preview'} fail={fail} show={previewImage} />}
          </div>
          {show.bottom && <Splitter axis="y" value={height} set={setHeight} sign={-1} name="bottom" />}
          <div className="bottom" style={{ height, display: show.bottom ? undefined : 'none' }}>
            <div className="tabs">{BOTTOM.map((b) => <div key={b} className={'tab' + (b === bottom ? ' active' : '')} onClick={() => setBottom(b)}>{b}{b === 'Problems' && problems.length ? ` (${problems.length})` : ''}</div>)}</div>
            <div className="bottombody">
              <div className="fill" style={{ display: bottom === 'Terminal' ? undefined : 'none' }}><Terminal key={project || 'none'} /></div>
              {bottom === 'Problems' && <div className="scroll pad">{problems.length ? <><button onClick={() => setProblems([])}>Clear</button>{problems.map((p, i) => <button key={i} className="item log" onClick={() => setModal({ problem: p })}><small>{p.source}</small>{p.message}</button>)}</> : <p className="muted">No problems reported.</p>}</div>}
              {bottom === 'Tests' && <pre className="scroll pad">{output.test || 'No test runs yet. Ask the agent to run the tests.'}</pre>}
              {bottom === 'Build' && <pre className="scroll pad">{(output.build + output.command) || 'No build or server output yet.'}</pre>}
              {bottom === 'Git changes' && <div className="scroll pad"><P.Git c={c} /></div>}
              {bottom === 'Logs' && <div className="scroll pad"><P.Usage c={c} /></div>}
            </div>
          </div>
        </div>
        {show.agent && <><Splitter axis="x" value={agentWidth} set={setAgentWidth} sign={-1} name="agent" />
          <div style={{ width: agentWidth }} className="agentwrap"><AgentPanel c={c} mode={mode} setMode={setMode} status={status} selection={selection} images={images} addImages={addImages}
            removeImage={(id) => setImages((i) => i.filter((x) => x.id !== id))} send={send} preview={previewImage} file={tab?.kind === 'file' ? tab.path! : ''} progress={() => setModal({ progress: true })} /></div></>}
      </div>

      {modal?.fields && <FormModal key={modal.title} {...modal} onClose={() => setModal(null)} />}
      {modal?.image && <Modal title={modal.label} wide onClose={() => setModal(null)}><img className="full" src={modal.src} alt={modal.label} /></Modal>}
      {modal?.vision && <Modal title="This model cannot read images" onClose={() => setModal(null)}>
        <p>Pick a model that can, then send your request again.</p>
        {models.filter((m) => m.vision !== false && m.id !== model).map((m) => <button key={m.id} className="item" onClick={() => { setModel(m.id); setModal(null); }}>{m.id}<small>{m.vision ? 'Vision: yes' : 'Vision: not tested yet'}</small></button>)}
      </Modal>}
      {modal?.problem && <Modal title="Error and debug" onClose={() => setModal(null)}>
        <small>{modal.problem.source}</small><pre>{modal.problem.message}</pre>
        <div className="actions"><button onClick={() => navigator.clipboard.writeText(modal.problem.message)}>Copy</button>
          <button className="primary" disabled={status.state !== 'idle'} onClick={() => { const p = modal.problem; setModal(null); send(`Explain and fix this error from ${p.source}:\n${p.message}`, false); }}>Ask AI to fix</button></div>
      </Modal>}
      {modal?.progress && <Modal title="Task progress" onClose={() => setModal(null)}>
        <p><b>{status.state}</b> {status.activity}</p>
        {(session?.plan || []).map((s: any, i: number) => <p key={i}>{s.status === 'done' ? '✓' : s.status === 'doing' ? '▶' : '○'} {s.text}</p>)}
        <div className="actions">{status.state !== 'idle' && <button className="danger" onClick={() => api(`/api/sessions/${session.id}/stop`, {}).catch(fail)}>Stop</button>}<button onClick={() => setModal(null)}>Close</button></div>
      </Modal>}
      {palette !== null && <Modal title="Command palette" onClose={() => setPalette(null)}>
        <input autoFocus value={palette} placeholder="Type a file name, or > for commands" onChange={(e) => setPalette(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && results[0] && run(results[0][1])} />
        <div className="scroll results">{results.map(([l, fn]) => <button key={l} className="item" onClick={() => run(fn)}>{l}</button>)}</div>
      </Modal>}
      <ApprovalModal approvals={approvals} theme={theme} DiffView={DiffView}
        decide={(a, decision) => { setApprovals((l) => l.filter((x) => x.id !== a.id)); api(`/api/approvals/${session.id}/${a.id}`, { decision }).catch(fail); }}
        stop={() => { setApprovals([]); api(`/api/sessions/${session.id}/stop`, {}).catch(fail); }} />
      {toast && <div className={'toast' + (toast.error ? ' error' : '')} role="status" onClick={() => setToast(null)}>{toast.text}</div>}
    </div>
  );
}

function Preview({ hidden, fail, show }: { hidden: boolean; fail: (e: any) => void; show: (label: string, src: string) => void }) {
  const [url, setUrl] = useState('http://localhost:5173');
  const [src, setSrc] = useState('');
  const [size, setSize] = useState('100%');
  const [report, setReport] = useState<any[] | null>(null);
  const [busy, setBusy] = useState(false);
  const inspect = () => { setBusy(true); api('/api/browser', { url }).then(setReport).catch(fail).finally(() => setBusy(false)); };
  return (
    <div className="preview" style={{ display: hidden ? 'none' : undefined }}>
      <form className="row pad" onSubmit={(e) => { e.preventDefault(); setSrc(''); setTimeout(() => setSrc(/^https?:\/\//.test(url) ? url : 'http://' + url)); }}>
        <input className="grow" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="Address" />
        <button>Go</button>
        <select value={size} onChange={(e) => setSize(e.target.value)} aria-label="Width"><option value="100%">Desktop</option><option value="820px">Tablet</option><option value="390px">Mobile</option></select>
        <button type="button" onClick={inspect} disabled={busy}>{busy ? 'Checking…' : 'Check all sizes'}</button>
      </form>
      {report && <div className="report row">{report.map((r) => (
        <div key={r.viewport} className="card"><img className="thumb" src={r.image} alt={r.viewport} onClick={() => show(r.viewport, r.image)} /><b>{r.viewport}</b>
          <small>{r.console_errors.length} console errors · {r.broken_images.length} broken images · {r.horizontal_overflow ? 'overflows' : 'no overflow'}</small></div>))}
        <button className="ghost" onClick={() => setReport(null)}>✕</button></div>}
      <div className="frame">{src ? <iframe title="Preview" src={src} style={{ width: size }} sandbox="allow-scripts allow-same-origin allow-forms allow-modals" /> : <p className="muted">Start your app, enter its address and press Go.</p>}</div>
    </div>
  );
}
