# Requirement status

**Tested** = run automatically here (Linux, stand-in model) · **Built** = code present, not yet proven ·
**Your PC** = needs your Windows machine and real gateway.

| Requirement | Status |
|---|---|
| Single window, sidebar, editor, agent panel, bottom panel, resize/collapse, themes, shortcuts, command palette | Tested (window driven and screenshotted); resize by mouse: Built |
| Popups: project, provider/key, permissions, terminal, computer, settings, error/debug, task progress | File and terminal approvals, settings, open project: Tested; others: Built |
| Read/search/create/edit project files, diff before apply | Tested |
| Run terminal commands and tests, verify output | Tested |
| Sessions, stop, continue, project memory | Tested; pause/resume: Built |
| Secret-file protection, path lock, command refusal | Tested (see limits in README) |
| Upload PNG/JPG/WEBP, vision detection, refuse blind models | Tested with stand-in; real model: Your PC |
| Screenshot to UI, design iteration | Tools Tested (browser, compare); design quality depends on your model: Your PC |
| Desktop/tablet/mobile checks, console errors, overflow, broken images, comparison | Tested |
| Full-stack generation, database setup, migrations, auth | Done by the agent through files + terminal. Not yet demonstrated with a real model |
| Database checks | SQLite/port check Built; PostgreSQL/MySQL/MongoDB login is not tested by the app itself |
| Computer control: screenshot, mouse, keyboard, scroll, drag, windows, open app | Calls run on Linux virtual screen; Windows: see CI "Desktop control test", then Your PC |
| Pause/Stop overlay, Ctrl+Alt+S, sensitive-window block | Built; Your PC |
| Git status/diff/commit | Tested |
| Custom providers, backup API keys, model fallback | Tested with stand-ins; real providers: Your PC |
| CLI agent features: backups, delete off, line endings kept, gateway key variable | Tested |
| open_application (VS Code, Explorer, browser) | Built; Your PC |
| Automation (repeat while app is open), usage tracking, logs | Built |
| Windows installer | Built by GitHub Actions; check the latest run |

## Not included in version 0.1
- Replies appear step by step, not word by word (no streaming).
- No code signing, auto-update, or multi-monitor control (primary screen only).
- No dedicated database browser panel.
