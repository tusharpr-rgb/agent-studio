# Design (option A, approved 16 Dec 2026)

**Approaches considered:** (A) Electron + React with a Python engine; (B) customised VS Code; (C) Tauri + Python.
A was chosen: mature editor and terminal, exact single-window layout, Python suits desktop control.

**Parts:** `app/electron` (window, engine process, stop hotkey, overlay) · `app/src` (interface) ·
`backend/agent_app` (agent loop, tools, approvals, secret guard, gateway, browser, computer, terminal, SQLite store).
The window talks to the engine only on 127.0.0.1 with a random per-launch token.

There was no existing agent code available, so this is a new codebase with one agent for all modes.
