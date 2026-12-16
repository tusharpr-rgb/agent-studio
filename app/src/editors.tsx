import { useEffect, useRef } from 'react';
import monaco, { language } from './monaco';

export function CodeEditor({ path, value, theme, line, onChange, onSave, onSelect }: {
  path: string; value: string; theme: string; line?: number;
  onChange: (v: string) => void; onSave: () => void; onSelect: (s: { path: string; text: string } | null) => void;
}) {
  const el = useRef<HTMLDivElement>(null);
  const editor = useRef<any>(null);
  const cb = useRef({ onChange, onSave, onSelect, path });
  cb.current = { onChange, onSave, onSelect, path };

  useEffect(() => {
    const ed = monaco.editor.create(el.current!, { automaticLayout: true, minimap: { enabled: true }, fontSize: 13, model: null });
    ed.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => cb.current.onSave());
    ed.onDidChangeModelContent(() => cb.current.onChange(ed.getValue()));
    ed.onDidChangeCursorSelection(() => {
      const text = ed.getModel()?.getValueInRange(ed.getSelection()!) || '';
      cb.current.onSelect(text.trim() ? { path: cb.current.path, text } : null);
    });
    editor.current = ed;
    return () => { ed.getModel()?.dispose(); ed.dispose(); };
  }, []);

  useEffect(() => {
    const uri = monaco.Uri.parse('file:///' + encodeURI(path));
    const model = monaco.editor.getModel(uri) || monaco.editor.createModel(value, language(path), uri);
    if (model.getValue() !== value) model.setValue(value);
    if (editor.current.getModel() !== model) { editor.current.setModel(model); cb.current.onSelect(null); }
  }, [path, value]);

  useEffect(() => { monaco.editor.setTheme(theme === 'dark' ? 'vs-dark' : 'vs'); }, [theme]);
  useEffect(() => { if (line) { editor.current.revealLineInCenter(line); editor.current.setPosition({ lineNumber: line, column: 1 }); } }, [line, path]);

  return <div className="fill" ref={el} />;
}

export function DiffView({ path, before, after, theme }: { path: string; before: string; after: string; theme: string }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    monaco.editor.setTheme(theme === 'dark' ? 'vs-dark' : 'vs');
    const ed = monaco.editor.createDiffEditor(el.current!, { automaticLayout: true, readOnly: true, renderSideBySide: true, fontSize: 12, useInlineViewWhenSpaceIsLimited: false });
    const original = monaco.editor.createModel(before, language(path));
    const modified = monaco.editor.createModel(after, language(path));
    ed.setModel({ original, modified });
    return () => { ed.dispose(); original.dispose(); modified.dispose(); };
  }, [path, before, after]);
  return <div className="fill" ref={el} />;
}
