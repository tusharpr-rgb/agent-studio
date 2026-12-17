import { useEffect, useRef, useState } from 'react';
import { api } from './api';
import { Ctx } from './panels';
import { Markdown, Modal } from './ui';

export const MODES = [['coding', 'Coding'], ['design', 'Design'], ['fullstack', 'Full-Stack'], ['computer', 'Computer Control']];

export function AgentPanel({ c, mode, setMode, status, selection, images, addImages, removeImage, send, preview, file, progress }: {
  file: string; progress: () => void;
  c: Ctx; mode: string; setMode: (m: string) => void; status: { state: string; activity: string };
  selection: any; images: any[]; addImages: (f: FileList | File[]) => void; removeImage: (id: string) => void;
  send: (text: string, withSelection: boolean) => Promise<boolean>; preview: (label: string, src: string) => void;
}) {
  const [text, setText] = useState('');
  const [useSelection, setUse] = useState(true);
  const [useFile, setUseFile] = useState(false);
  const feed = useRef<HTMLDivElement>(null);
  const events: any[] = c.session?.events || [];
  const busy = status.state !== 'idle';
  useEffect(() => { feed.current?.scrollTo(0, feed.current.scrollHeight); }, [events.length, status.activity]);

  const submit = async (t = text) => {
    if (busy || (!t.trim() && !images.length)) return;
    const note = useFile && file ? `\n\n(Current file: ${file})` : '';
    if (await send(t + note, useSelection && !!selection)) setText('');
  };
  const control = (a: string) => c.session && api(`/api/sessions/${c.session.id}/${a}`, {}).catch(c.fail);
  const changed = [...new Set(events.filter((e) => e.type === 'file_changed').map((e) => e.path))];

  return (
    <aside className="agent" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); addImages(e.dataTransfer.files); }}>
      <div className="row pad">
        <select value={mode} onChange={(e) => setMode(e.target.value)} disabled={busy} aria-label="Mode">{MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select className="grow" value={c.model} onChange={(e) => c.setModel(e.target.value)} disabled={busy} aria-label="Model">
          <option value="">Choose model…</option>
          {c.models.map((m) => <option key={m.id} value={m.id}>{m.id}{m.vision ? ' 👁' : ''}</option>)}
        </select>
      </div>
      {!!c.session?.plan?.length && <div className="plan" title="Open task progress" onClick={progress}>{c.session.plan.map((s: any, i: number) => <div key={i} className={s.status}>{s.status === 'done' ? '✓' : s.status === 'doing' ? '▶' : '○'} {s.text}</div>)}</div>}
      {!!changed.length && <div className="changed">Modified: {changed.map((p) => <button key={p} className="chip" onClick={() => {
        const e = [...events].reverse().find((x) => x.type === 'file_changed' && x.path === p);
        e.before !== undefined ? c.showDiff('Agent change', p, e.before, e.after) : c.open(p);
      }}>{p}</button>)}</div>}
      <div className="feed" ref={feed}>
        {!events.length && <div className="muted">Describe what to build or change. Attach, paste or drop screenshots here.
          {['Explain this project', 'Run the tests and fix failures', 'Build this screenshot'].map((s) => <button key={s} className="item" onClick={() => setText(s)}>{s}</button>)}</div>}
        {events.map((e, i) => {
          if (e.type === 'user') return <div key={i} className="msg user">{e.text}{!!e.images?.length && <small>{e.images.length} image(s) attached</small>}</div>;
          if (e.type === 'assistant') return <div key={i} className="msg"><Markdown text={e.text} /></div>;
          if (e.type === 'fallback') return <div key={i} className="muted small">↪ {e.text}</div>;
          if (e.type === 'error') return <div key={i} className="msg error">{e.message}</div>;
          if (e.type === 'tool') {
            const done = events.some((x) => x.type === 'tool' && x.call === e.call && x.state !== 'running');
            if (e.state === 'running' && done) return null;
            const start = events.find((x) => x.call === e.call && x.detail !== undefined);
            return <details key={i} className={'tool ' + e.state}><summary>{e.state === 'ok' ? '✓' : e.state === 'failed' ? '✗' : '…'} {e.name} <small>{start?.detail}</small></summary><pre>{e.result}</pre></details>;
          }
          if (e.type === 'approval_done') return <div key={i} className="muted small">{e.decision === 'deny' ? 'Denied' : 'Approved'}: {e.title}</div>;
          if (e.type === 'screenshot' && e.image) return <figure key={i}><img className="thumb" src={e.image} alt={e.label} onClick={() => preview(e.label, e.image)} /><figcaption>{e.label}</figcaption></figure>;
          return null;
        })}
      </div>
      {busy && <div className="row pad status">
        <span className="grow">{status.state === 'paused' ? 'Paused' : status.activity || 'Working…'}</span>
        <button onClick={() => control(status.state === 'paused' ? 'resume' : 'pause')}>{status.state === 'paused' ? 'Resume' : 'Pause'}</button>
        <button className="danger" onClick={() => control('stop')}>Stop</button>
      </div>}
      <div className="composer">
        {selection && <label className="chip"><input type="checkbox" checked={useSelection} onChange={(e) => setUse(e.target.checked)} /> Selection from {selection.path}</label>}
        {selection && <div className="row">{['Explain', 'Improve', 'Debug'].map((v) => <button key={v} disabled={busy} onClick={() => send(`${v} the selected code.`, true)}>{v}</button>)}</div>}
        {file && !selection && <label className="chip"><input type="checkbox" checked={useFile} onChange={(e) => setUseFile(e.target.checked)} /> Ask about {file}</label>}
        {!!images.length && <div className="row wrap">{images.map((im) => <span key={im.id} className="attach"><img src={im.url} alt="Attachment" onClick={() => preview('Attachment', im.url)} /><button onClick={() => removeImage(im.id)} aria-label="Remove">✕</button></span>)}</div>}
        <textarea rows={3} value={text} placeholder="Ask the agent… (Enter to send, Shift+Enter for new line)" onChange={(e) => setText(e.target.value)}
          onPaste={(e) => e.clipboardData.files.length && addImages(e.clipboardData.files)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }} />
        <div className="row">
          <label className="button">Attach images<input type="file" hidden multiple accept="image/png,image/jpeg,image/webp" onChange={(e) => { addImages(e.target.files!); e.target.value = ''; }} /></label>
          <span className="grow" />
          <button className="primary" disabled={busy} onClick={() => submit()}>Send</button>
        </div>
      </div>
    </aside>
  );
}

export function ApprovalModal({ approvals, theme, decide, stop, DiffView }: { approvals: any[]; theme: string; decide: (a: any, d: string) => void; stop: (a: any) => void; DiffView: any }) {
  const a = approvals[0];
  if (!a) return null;
  const titles: any = { file: 'File change approval', command: 'Terminal command approval', computer: 'Computer control approval', browser: 'Browser approval' };
  return (
    <Modal title={titles[a.category] || 'Permission'} wide={a.category === 'file'} urgent>
      <p><b>{a.title}</b>{approvals.length > 1 && <small> ({approvals.length - 1} more waiting)</small>}</p>
      {a.category === 'file' ? <div className="diffbox"><DiffView path={a.detail.path} before={a.detail.before} after={a.detail.after} theme={theme} /></div>
        : <pre>{a.detail.command || a.detail.action}</pre>}
      <div className="actions">
        <button className="danger" onClick={() => stop(a)}>Stop agent</button>
        <span className="grow" />
        <button onClick={() => decide(a, 'deny')}>Deny</button>
        {a.can_always && <button onClick={() => decide(a, 'always')}>Allow for this session</button>}
        <button className="primary" onClick={() => decide(a, 'approve')}>Allow once</button>
      </div>
    </Modal>
  );
}
