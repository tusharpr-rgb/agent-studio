"""Project file operations, search, processes, git and dependency detection."""
import asyncio
import os
import shutil
import signal
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .guard import SKIP_DIRS, Denied, clean_env, is_secret, redact, safe_path

MAX_READ = 1_000_000
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def tree(root, rel="."):
    base = safe_path(root, rel)
    out = []
    for p in sorted(base.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
        if p.name in SKIP_DIRS:
            continue
        out.append({"name": p.name, "path": p.relative_to(Path(root).resolve()).as_posix(),
                    "dir": p.is_dir(), "secret": is_secret(p.name)})
    return out


def walk(root, limit=4000):
    root = Path(root).resolve()
    count = 0
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not is_secret(d)]
        for name in files:
            p = Path(dirpath) / name
            if is_secret(name) or p.is_symlink():
                continue
            yield p.relative_to(root).as_posix()
            count += 1
            if count >= limit:
                return


def read(root, rel):
    p = safe_path(root, rel)
    if p.stat().st_size > MAX_READ:
        raise Denied("File is too large to open (over 1 MB).")
    data = p.read_bytes()
    if b"\0" in data[:4000]:
        raise Denied("Binary file.")
    try:
        return data.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError as e:
        raise Denied("Not a UTF-8 text file; editing it could corrupt it.") from e


def backup(root, path):
    """Copy a file into .agent-backups before it is changed or deleted."""
    folder = Path(root).resolve() / ".agent-backups"
    folder.mkdir(exist_ok=True)
    (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    name = f"{datetime.now():%Y%m%d-%H%M%S-%f}-{path.name}.bak"
    shutil.copy2(path, folder / name)
    return f".agent-backups/{name}"


def write(root, rel, content):
    """Atomic write that keeps the file's BOM and Windows line endings, after a backup."""
    p = safe_path(root, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    old = p.read_bytes() if p.is_file() else b""
    content = content.replace("\r\n", "\n")
    if b"\r\n" in old:
        content = content.replace("\n", "\r\n")
    data = content.encode("utf-8-sig" if old.startswith(b"\xef\xbb\xbf") else "utf-8")
    saved = backup(root, p) if old and old != data else None
    temp = p.with_name(p.name + ".agent-tmp")
    temp.write_bytes(data)
    temp.replace(p)
    return saved


def search(root, query, limit=100):
    hits, needle = [], query.lower()
    if not needle:
        return hits
    for rel in walk(root):
        try:
            text = read(root, rel)
        except (Denied, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if needle in line.lower():
                hits.append({"path": rel, "line": n, "text": redact(line.strip()[:200])})
                if len(hits) >= limit:
                    return hits
    return hits


def kill_tree(proc):
    if proc.returncode is not None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, OSError):
        pass


async def spawn(cmd, cwd):
    kw = {"creationflags": NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
    return await asyncio.create_subprocess_shell(cmd, cwd=str(cwd), env=clean_env(), stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.STDOUT, stdin=asyncio.subprocess.DEVNULL, **kw)


async def run(cmd, cwd, timeout, on_output=None, on_proc=None):
    proc = await spawn(cmd, cwd)
    if on_proc:
        on_proc(proc)
    chunks = []

    async def pump():
        while data := await proc.stdout.read(2048):
            text = redact(data.decode("utf-8", errors="replace"))
            chunks.append(text)
            if on_output:
                await on_output(text)
        await proc.wait()

    try:
        await asyncio.wait_for(pump(), timeout)
    except asyncio.TimeoutError:
        kill_tree(proc)
        chunks.append(f"\n[timed out after {timeout}s]")
    except asyncio.CancelledError:
        kill_tree(proc)
        raise
    return proc.returncode, redact("".join(chunks))[-20000:]


def git(root, *args):
    if not root:
        raise Denied("Open a project first.")
    if not shutil.which("git"):
        raise Denied("Git is not installed.")
    r = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=root, capture_output=True, text=True,
                       errors="replace", env=clean_env(), creationflags=NO_WINDOW, timeout=60)
    return r.returncode, redact(r.stdout + r.stderr)


def git_status(root):
    code, out = git(root, "status", "--porcelain=v1", "-b", "-uall")
    if code:
        return {"repo": False, "branch": "", "files": []}
    lines = out.splitlines()
    return {"repo": True, "branch": lines[0][3:] if lines else "",
            "files": [{"status": l[:2].strip(), "path": l[3:].split(" -> ")[-1].strip('"')} for l in lines[1:]]}


def git_diff(root, path=None):
    paths = [path] if path else [f["path"] for f in git_status(root)["files"]]
    paths = [p for p in paths if not is_secret(p)]
    if not paths:
        return ""
    return git(root, "diff", "HEAD", "--", *paths)[1][-60000:]


def git_commit(root, message):
    git(root, "add", "-A")
    _, staged = git(root, "diff", "--cached", "--name-only")
    secret = [p for p in staged.splitlines() if is_secret(p)]
    if secret:
        git(root, "rm", "--cached", "-q", "--ignore-unmatch", "--", *secret)
    code, out = git(root, "commit", "-m", message)
    note = f"\nLeft out protected files: {', '.join(secret)}" if secret else ""
    return code, out + note


def dependencies():
    found = {}
    for name in ["python", "node", "npm", "git", "psql", "postgres", "mysql", "mysqld", "mongod", "sqlite3", "docker"]:
        found[name] = shutil.which(name) or (shutil.which(name + "3") if name == "python" else None)
    ports = {}
    for name, port in [("postgresql", 5432), ("mysql", 3306), ("mongodb", 27017), ("ai_gateway", 4000)]:
        with socket.socket() as s:
            s.settimeout(0.3)
            ports[name] = s.connect_ex(("127.0.0.1", port)) == 0
    return {"installed": {k: bool(v) for k, v in found.items()}, "listening": ports}
