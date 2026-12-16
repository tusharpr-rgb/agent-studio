import React, { useEffect, useState } from 'react';

export function Modal({ title, onClose, children, wide, urgent }: { title: string; onClose?: () => void; children: React.ReactNode; wide?: boolean; urgent?: boolean }) {
  useEffect(() => {
    if (!onClose) return; // permission requests cannot be dismissed with Escape
    const key = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [onClose]);
  return (
    <div className={'overlay' + (urgent ? ' urgent' : '')} onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className={'modal' + (wide ? ' wide' : '')} role="dialog" aria-modal="true" aria-label={title}>
        <header><b>{title}</b>{onClose && <button className="ghost" onClick={onClose} aria-label="Close">✕</button>}</header>
        <div className="body">{children}</div>
      </div>
    </div>
  );
}

export interface Field { key: string; label: string; type?: 'text' | 'password' | 'textarea' | 'select' | 'number' | 'folder'; options?: string[]; value?: string; placeholder?: string }

export function FormModal({ title, fields, submit, onClose, onSubmit, note }: {
  title: string; fields: Field[]; submit: string; note?: string; onClose: () => void; onSubmit: (v: Record<string, string>) => Promise<void>;
}) {
  const [values, set] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.key, f.value ?? f.options?.[0] ?? ''])));
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const go = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try { await onSubmit(values); onClose(); } catch (err: any) { setError(err.message); setBusy(false); }
  };
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={go}>
        {note && <p className="muted">{note}</p>}
        {fields.map((f, i) => {
          const props = { value: values[f.key], autoFocus: i === 0, placeholder: f.placeholder, onChange: (e: any) => set({ ...values, [f.key]: e.target.value }) };
          return (
            <label key={f.key}>{f.label}
              {f.type === 'textarea' ? <textarea rows={5} {...props} />
                : f.type === 'select' ? <select {...props}>{f.options!.map((o) => <option key={o}>{o}</option>)}</select>
                  : f.type === 'folder' ? (
                    <span className="row"><input {...props} />
                      {window.native && <button type="button" onClick={async () => { const p = await window.native.pickFolder(); if (p) set({ ...values, [f.key]: p }); }}>Browse…</button>}
                    </span>)
                    : <input type={f.type || 'text'} {...props} />}
            </label>
          );
        })}
        {error && <p className="error">{error}</p>}
        <div className="actions"><button type="button" onClick={onClose}>Cancel</button><button className="primary" disabled={busy}>{busy ? 'Working…' : submit}</button></div>
      </form>
    </Modal>
  );
}

// Small Markdown view built from React elements, so file content is never injected as HTML.
export function Markdown({ text }: { text: string }) {
  const out: React.ReactNode[] = [];
  const inline = (s: string) => s.split(/(`[^`]+`|\*\*[^*]+\*\*)/g).map((p, i) =>
    p.startsWith('`') && p.length > 2 ? <code key={i}>{p.slice(1, -1)}</code> : p.startsWith('**') && p.length > 4 ? <b key={i}>{p.slice(2, -2)}</b> : p);
  text.split(/```/).forEach((block, b) => {
    if (b % 2) { out.push(<pre key={b}>{block.replace(/^[\w+-]*\n/, '')}</pre>); return; }
    block.split('\n').forEach((line, n) => {
      const key = `${b}-${n}`;
      const h = line.match(/^(#{1,4})\s+(.*)/);
      if (h) out.push(React.createElement('h' + h[1].length, { key }, inline(h[2])));
      else if (/^\s*[-*]\s+/.test(line)) out.push(<li key={key}>{inline(line.replace(/^\s*[-*]\s+/, ''))}</li>);
      else if (line.trim()) out.push(<p key={key}>{inline(line)}</p>);
    });
  });
  return <div className="markdown">{out}</div>;
}
