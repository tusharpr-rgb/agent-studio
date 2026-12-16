import { useEffect, useRef } from 'react';
import { Terminal as XTerm } from '@xterm/xterm';
import { FitAddon } from '@xterm/addon-fit';
import '@xterm/xterm/css/xterm.css';
import { socket } from './api';

export function Terminal() {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const term = new XTerm({ fontSize: 13, convertEol: false, theme: { background: '#14161a' } });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(el.current!);
    const ws = socket('/ws/terminal');
    const send = (m: any) => ws.readyState === 1 && ws.send(JSON.stringify(m));
    const resize = () => {
      if (!el.current?.offsetParent) return; // hidden tab
      fit.fit();
      send({ cols: term.cols, rows: term.rows });
    };
    ws.onopen = resize;
    ws.onmessage = (e) => term.write(JSON.parse(e.data).data);
    ws.onclose = () => term.write('\r\n[terminal closed]\r\n');
    term.onData((data) => send({ data }));
    const observer = new ResizeObserver(resize);
    observer.observe(el.current!);
    return () => { observer.disconnect(); ws.onclose = null; ws.close(); term.dispose(); };
  }, []);
  return <div className="fill terminal" ref={el} />;
}
