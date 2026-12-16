"""Interactive terminal backed by a real PTY (ConPTY on Windows)."""
import os
import sys
import threading

from .guard import clean_env


class Terminal:
    def __init__(self, cwd, on_data):
        cwd = cwd or os.path.expanduser("~")
        if sys.platform == "win32":
            from winpty import PtyProcess
            self.p = PtyProcess.spawn("powershell.exe -NoLogo", cwd=cwd, env=clean_env())
        else:
            from ptyprocess import PtyProcessUnicode
            self.p = PtyProcessUnicode.spawn([os.environ.get("SHELL", "/bin/bash")], cwd=cwd,
                                             env={**clean_env(), "TERM": "xterm-256color"})
        threading.Thread(target=self._pump, args=(on_data,), daemon=True).start()

    def _pump(self, on_data):
        try:
            while True:
                data = self.p.read(4096)
                if data:
                    on_data(data)
        except (EOFError, OSError, ValueError):
            on_data(None)

    def write(self, data):
        self.p.write(data)

    def resize(self, cols, rows):
        self.p.setwinsize(max(rows, 2), max(cols, 10))

    def close(self):
        try:
            self.p.terminate(force=True)
        except Exception:
            pass
