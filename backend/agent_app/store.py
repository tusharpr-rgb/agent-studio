"""SQLite persistence: settings, sessions, memory, usage, logs, automations."""
import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("AGENT_DATA_DIR")
    if not base:
        root = os.environ.get("APPDATA") if sys.platform == "win32" else str(Path.home() / ".config")
        base = str(Path(root) / "AgentStudio")
    path = Path(base)
    path.mkdir(parents=True, exist_ok=True)
    return path


SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, project TEXT, title TEXT, mode TEXT, model TEXT,
  messages TEXT, plan TEXT, events TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, project TEXT, note TEXT, created REAL);
CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY, ts REAL, model TEXT, prompt INTEGER, completion INTEGER);
CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY, ts REAL, level TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS automations(id INTEGER PRIMARY KEY, project TEXT, name TEXT, prompt TEXT, mode TEXT,
  every_minutes INTEGER, last_run REAL);
"""

DEFAULT_SETTINGS = {"review_edits": True, "theme": "dark", "max_steps": 40, "command_timeout": 300,
                    "default_model": "", "default_provider": "gateway", "allow_delete": False, "max_tokens": 8192, "recent_projects": []}


class Store:
    def __init__(self, path=None):
        self.db = sqlite3.connect(str(path or data_dir() / "agent.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.executescript(SCHEMA)

    def run(self, sql, *args):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.lastrowid

    def all(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def get(self, key, default=None):
        rows = self.all("SELECT value FROM kv WHERE key=?", key)
        return json.loads(rows[0]["value"]) if rows else default

    def set(self, key, value):
        self.run("INSERT OR REPLACE INTO kv VALUES(?,?)", key, json.dumps(value))

    def settings(self):
        return {**DEFAULT_SETTINGS, **self.get("settings", {})}

    def log(self, level, message):
        self.run("INSERT INTO logs(ts,level,message) VALUES(?,?,?)", time.time(), level, message[:4000])

    def new_session(self, project, mode="coding", model="", title="New session"):
        sid = uuid.uuid4().hex[:12]
        self.run("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?,?)", sid, project or "", title, mode, model,
                 "[]", "[]", "[]", time.time())
        return sid

    def session(self, sid):
        rows = self.all("SELECT * FROM sessions WHERE id=?", sid)
        if not rows:
            return None
        row = rows[0]
        for key in ("messages", "plan", "events"):
            row[key] = json.loads(row[key])
        return row

    def save_session(self, s):
        self.run("UPDATE sessions SET title=?,mode=?,model=?,messages=?,plan=?,events=?,updated=? WHERE id=?",
                 s["title"], s["mode"], s["model"], json.dumps(s["messages"]), json.dumps(s["plan"]),
                 json.dumps(s["events"][-500:]), time.time(), s["id"])

    def sessions(self, project):
        return self.all("SELECT id,title,mode,model,updated FROM sessions WHERE project=? ORDER BY updated DESC",
                        project or "")
