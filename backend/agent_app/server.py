"""Local HTTP/WebSocket API used only by the desktop window (127.0.0.1 + per-launch token)."""
import asyncio
import base64
import io
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import browser, computer, workspace as ws
from .agent import Hub
from .gateway import Gateway, GatewayError
from .guard import Denied
from .store import Store, data_dir
from .terminal import Terminal
from .tools import data_url, new_id


def create_app(token=None, store=None):
    token = token or os.environ.get("AGENT_TOKEN") or secrets.token_urlsafe(24)
    store = store or Store()
    gateway = Gateway(store)
    hub = Hub(store, gateway)

    @asynccontextmanager
    async def lifespan(app):
        # reopen the last project; on first start use the CLI agent's workspace if it exists
        default = os.environ.get("AGENT_DEFAULT_WORKSPACE", r"D:\AI-Agent-Workspace")
        last = store.get("project") or default
        if Path(last).is_dir():
            hub.root = str(Path(last).resolve())
        job = asyncio.create_task(hub.scheduler())
        yield
        job.cancel()
        hub.shutdown()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.hub, app.state.token = hub, token

    @app.middleware("http")
    async def auth(request: Request, call_next):
        if request.method != "OPTIONS" and not secrets.compare_digest(request.headers.get("x-agent-token", ""), token):
            return JSONResponse({"detail": "unauthorised"}, 401)
        return await call_next(request)

    app.add_middleware(CORSMiddleware, allow_origins=["null", "http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(Denied)
    @app.exception_handler(GatewayError)
    @app.exception_handler(computer.ComputerError)
    @app.exception_handler(ValueError)
    @app.exception_handler(OSError)
    async def known_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 400)

    def state():
        return {"project": hub.root, "settings": store.settings(), "providers": gateway.providers(),
                "fallbacks": gateway.fallbacks()}

    @app.get("/api/state")
    async def get_state():
        return state()

    @app.put("/api/settings")
    async def put_settings(body: dict):
        store.set("settings", {**store.settings(), **body})
        return state()

    # ---- projects and files
    def open_root(path):
        p = Path(path).expanduser().resolve()
        if not p.is_dir():
            raise Denied("That folder does not exist.")
        if p == Path(p.anchor) or p == Path.home().resolve():
            raise Denied("Choose a specific project folder, not a whole drive or your home folder.")
        hub.root = str(p)
        store.set("project", hub.root)
        settings = store.settings()
        settings["recent_projects"] = [hub.root, *[r for r in settings["recent_projects"] if r != hub.root]][:8]
        store.set("settings", settings)
        return state()

    @app.post("/api/project/open")
    async def project_open(body: dict):
        return open_root(body["path"])

    @app.post("/api/project/new")
    async def project_new(body: dict):
        name = body["name"].strip()
        if not name or any(c in name for c in '<>:"/\\|?*') or name in (".", ".."):
            raise Denied("Invalid project name.")
        folder = Path(body["parent"]).expanduser() / name
        folder.mkdir(parents=False, exist_ok=False)
        (folder / "README.md").write_text(f"# {name}\n", encoding="utf-8")
        return open_root(str(folder))

    @app.get("/api/tree")
    async def get_tree(path: str = "."):
        return ws.tree(hub.root, path) if hub.root else []

    @app.get("/api/file")
    async def get_file(path: str):
        return {"path": path, "content": ws.read(hub.root, path)}

    @app.get("/api/image")
    async def get_image(path: str):
        from .guard import safe_path
        p = safe_path(hub.root, path)
        kind = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp", ".gif": "gif"}.get(p.suffix.lower())
        if not kind or p.stat().st_size > 20_000_000:
            raise Denied("Not a previewable image.")
        return {"url": f"data:image/{kind};base64," + base64.b64encode(p.read_bytes()).decode()}

    @app.put("/api/file")
    async def put_file(body: dict):
        ws.write(hub.root, body["path"], body["content"])
        return {"ok": True}

    @app.get("/api/files")
    async def all_files():
        return list(ws.walk(hub.root)) if hub.root else []

    @app.get("/api/search")
    async def get_search(q: str):
        return ws.search(hub.root, q) if hub.root else []

    # ---- providers and models
    @app.post("/api/providers")
    async def save_provider(body: dict):
        gateway.save_provider(body.get("id") or new_id(), body["name"], body["base_url"], body.get("key"),
                              body.get("models"), body.get("headers"), body.get("timeout"))
        return state()

    @app.delete("/api/providers/{pid}")
    async def delete_provider(pid: str):
        gateway.delete_provider(pid)
        return state()

    @app.delete("/api/providers/{pid}/keys")
    async def delete_keys(pid: str):
        gateway.keys.delete(pid)
        return state()

    @app.put("/api/fallbacks")
    async def put_fallbacks(body: dict):
        gateway.set_fallbacks(body["items"])
        return state()

    @app.get("/api/models")
    async def models(provider: str = "gateway"):
        return await gateway.models(provider)

    @app.post("/api/vision")
    async def vision(body: dict):
        if "value" in body:
            gateway.set_vision(body["provider"], body["model"], bool(body["value"]))
            return {"vision": bool(body["value"])}
        return {"vision": await gateway.probe_vision(body["provider"], body["model"])}

    # ---- uploads
    @app.post("/api/upload")
    async def upload(body: dict):
        from PIL import Image
        raw = base64.b64decode(body["data"].split(",")[-1])
        if len(raw) > 20_000_000:
            raise Denied("Image is larger than 20 MB.")
        img = Image.open(io.BytesIO(raw))
        if img.format not in ("PNG", "JPEG", "WEBP"):
            raise Denied("Use PNG, JPG or WEBP.")
        img = img.convert("RGB")
        img.thumbnail((2400, 4000))
        out = io.BytesIO()
        img.save(out, "PNG")
        folder = data_dir() / "references"
        folder.mkdir(exist_ok=True)
        image_id = new_id()
        (folder / image_id).write_bytes(out.getvalue())
        return {"id": image_id, "url": data_url(out.getvalue())}

    # ---- sessions and agent control
    @app.get("/api/sessions")
    async def sessions():
        return [{**s, "busy": hub.busy(s["id"])} for s in store.sessions(hub.root)]

    @app.post("/api/sessions")
    async def new_session(body: dict):
        sid = store.new_session(hub.root, body.get("mode", "coding"), body.get("model", ""))
        return store.session(sid)

    @app.get("/api/sessions/{sid}")
    async def get_session(sid: str):
        run = hub.runs.get(sid)
        s = run.session if run else store.session(sid)  # live state while running
        if not s:
            raise HTTPException(404)
        return {"id": s["id"], "title": s["title"], "mode": s["mode"], "model": s["model"], "plan": s["plan"],
                "events": s["events"], "busy": hub.busy(sid),
                "approvals": [r for _, r in run.pending.values()] if run else []}

    @app.delete("/api/sessions/{sid}")
    async def delete_session(sid: str):
        hub.control(sid, "stop")
        hub.runs.pop(sid, None)
        store.run("DELETE FROM sessions WHERE id=?", sid)
        return {"ok": True}

    @app.post("/api/sessions/{sid}/send")
    async def send(sid: str, body: dict):
        hub.send(sid, body.get("text", ""), body.get("images") or [], body.get("provider"), body.get("model"),
                 body.get("mode"), body.get("selection"))
        return {"ok": True}

    @app.post("/api/sessions/{sid}/{action}")
    async def control(sid: str, action: str):
        hub.control(sid, action)
        return {"ok": True}

    @app.post("/api/stop-all")
    async def stop_all():
        for sid in list(hub.runs):
            hub.control(sid, "stop")
        return {"ok": True}

    @app.post("/api/approvals/{sid}/{aid}")
    async def approval(sid: str, aid: str, body: dict):
        if sid in hub.runs and body.get("decision") in ("approve", "deny", "always"):
            hub.runs[sid].answer(aid, body["decision"])
        return {"ok": True}

    # ---- memory, automations, usage, logs
    @app.get("/api/memory")
    async def memory():
        return store.all("SELECT * FROM memory WHERE project=? ORDER BY id DESC", hub.root or "")

    @app.post("/api/memory")
    async def add_memory(body: dict):
        store.run("INSERT INTO memory(project,note,created) VALUES(?,?,strftime('%s','now'))", hub.root or "", body["note"])
        return {"ok": True}

    @app.delete("/api/memory/{mid}")
    async def del_memory(mid: int):
        store.run("DELETE FROM memory WHERE id=?", mid)
        return {"ok": True}

    @app.get("/api/automations")
    async def automations():
        return store.all("SELECT * FROM automations WHERE project=?", hub.root or "")

    @app.post("/api/automations")
    async def add_automation(body: dict):
        store.run("INSERT INTO automations(project,name,prompt,mode,every_minutes,last_run) VALUES(?,?,?,?,?,strftime('%s','now'))",
                  hub.root or "", body["name"], body["prompt"], body.get("mode", "coding"), int(body.get("every_minutes") or 0))
        return {"ok": True}

    @app.delete("/api/automations/{aid}")
    async def del_automation(aid: int):
        store.run("DELETE FROM automations WHERE id=?", aid)
        return {"ok": True}

    @app.post("/api/automations/{aid}/run")
    async def run_automation(aid: int):
        return {"session": hub.run_automation(aid)}

    @app.get("/api/usage")
    async def usage():
        return store.all("SELECT model, COUNT(*) calls, SUM(prompt) prompt, SUM(completion) completion FROM usage GROUP BY model")

    @app.get("/api/logs")
    async def logs():
        return store.all("SELECT ts,level,message FROM logs ORDER BY id DESC LIMIT 200")

    # ---- git
    @app.get("/api/git/status")
    async def git_status():
        return ws.git_status(hub.root) if hub.root else {"repo": False, "branch": "", "files": []}

    @app.get("/api/git/diff")
    async def git_diff(path: str):
        from .guard import safe_path
        p = safe_path(hub.root, path)
        code, before = ws.git(hub.root, "show", f"HEAD:{path}")
        return {"before": before if code == 0 else "", "after": ws.read(hub.root, path) if p.exists() else ""}

    @app.post("/api/git/init")
    async def git_init():
        return {"output": ws.git(hub.root, "init")[1]}

    @app.post("/api/git/commit")
    async def git_commit(body: dict):
        code, out = ws.git_commit(hub.root, body["message"])
        if code:
            raise Denied(out)
        return {"output": out}

    # ---- tools used directly from the window
    @app.get("/api/deps")
    async def deps():
        return ws.dependencies()

    @app.post("/api/browser")
    async def browser_check(body: dict):
        results = await browser.check(body["url"])
        for r in results:
            r["image"] = data_url(r.pop("png"))
        return results

    @app.post("/api/computer/screenshot")
    async def screenshot():
        png, size = computer.screenshot()
        return {"image": data_url(png), "size": size, "windows": computer.windows()}

    # ---- websockets
    async def accept(sock: WebSocket):
        if not secrets.compare_digest(sock.query_params.get("token", ""), token):
            await sock.close(1008)
            return False
        await sock.accept()
        return True

    async def bridge(sock, queue, on_text=None):
        async def sender():
            while (item := await queue.get()) is not None:
                await sock.send_json(item)
            await sock.close()

        task = asyncio.create_task(sender())
        try:
            while True:
                message = await sock.receive_json()
                if on_text:
                    on_text(message)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            task.cancel()

    @app.websocket("/ws/events")
    async def events(sock: WebSocket):
        if not await accept(sock):
            return
        queue = asyncio.Queue()
        hub.subscribers.add(queue)
        try:
            await bridge(sock, queue)
        finally:
            hub.subscribers.discard(queue)

    @app.websocket("/ws/terminal")
    async def terminal(sock: WebSocket):
        if not await accept(sock):
            return
        queue, loop = asyncio.Queue(), asyncio.get_running_loop()
        term = Terminal(hub.root, lambda data: loop.call_soon_threadsafe(queue.put_nowait, None if data is None else {"data": data}))

        def on_message(m):
            if "data" in m:
                term.write(m["data"])
            elif "cols" in m:
                term.resize(m["cols"], m["rows"])

        try:
            await bridge(sock, queue, on_message)
        finally:
            term.close()

    return app
