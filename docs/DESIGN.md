# Design (option A, approved 16 Dec 2026)

**Approaches considered:** (A) Electron + React with a Python engine; (B) customised VS Code; (C) Tauri + Python.
A was chosen: mature editor and terminal, exact single-window layout, Python suits desktop control.

**Parts:** `app/electron` (window, engine process, stop hotkey, overlay) · `app/src` (interface) ·
`backend/agent_app` (agent loop, tools, approvals, secret guard, gateway, browser, computer, terminal, SQLite store).
The window talks to the engine only on 127.0.0.1 with a random per-launch token.

Built first without existing code; the features of the owner's earlier CLI agent were then merged in (one agent, all modes).
