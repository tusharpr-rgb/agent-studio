"""End-to-end tests against a stand-in gateway (no real model needed)."""
import asyncio
import base64
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Request

sys.path.insert(0, str(Path(__file__).parents[1]))
os.environ["AGENT_DATA_DIR"] = tempfile.mkdtemp()
from agent_app import guard  # noqa: E402
from agent_app.server import create_app  # noqa: E402
from agent_app.store import Store  # noqa: E402

fake = FastAPI()
SCRIPT, SEEN = [], []


@fake.get("/v1/models")
def models():
    return {"data": [{"id": "test-model"}, {"id": "blind-model"}]}


@fake.get("/v1/model/info")
def info():
    return {"data": [{"model_name": "blind-model", "model_info": {"supports_vision": False}},
                     {"model_name": "test-model", "model_info": {"supports_vision": True}}]}


@fake.post("/v1/chat/completions")
async def chat(request: Request):
    body = await request.json()
    SEEN.append(body)
    step = SCRIPT.pop(0) if SCRIPT else "done"
    if isinstance(step, str):
        message = {"role": "assistant", "content": step}
    else:
        message = {"role": "assistant", "content": "", "tool_calls": [
            {"id": f"c{len(SEEN)}_{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(step)]}
    return {"choices": [{"message": message}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def serve(app):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}"


@pytest.fixture(scope="module")
def env():
    gateway_url = serve(fake)
    store = Store()
    store.set("providers", [{"id": "gateway", "name": "test", "base_url": gateway_url + "/v1"}])
    url = serve(create_app("t0ken", store))
    project = Path(tempfile.mkdtemp()) / "proj"
    project.mkdir()
    (project / ".env").write_text("DB_PASSWORD=supersecret\n")
    client = httpx.Client(base_url=url, headers={"x-agent-token": "t0ken"}, timeout=60, trust_env=False)
    assert client.post("/api/project/open", json={"path": str(project)}).status_code == 200
    return client, project, url


def run(client, text, decide="approve", model="test-model", **extra):
    sid = client.post("/api/sessions", json={"mode": extra.get("mode", "coding")}).json()["id"]
    r = client.post(f"/api/sessions/{sid}/send", json={"text": text, "model": model, **extra})
    assert r.status_code == 200, r.text
    asked = []
    for _ in range(600):
        s = client.get(f"/api/sessions/{sid}").json()
        for a in s["approvals"]:
            asked.append(a)
            client.post(f"/api/approvals/{sid}/{a['id']}", json={"decision": decide})
        if not s["busy"]:
            return s, asked
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_token_required(env):
    client, _, url = env
    assert httpx.get(url + "/api/state", trust_env=False).status_code == 401


def test_secret_files_are_refused(env):
    client, project, _ = env
    assert client.get("/api/file", params={"path": ".env"}).status_code == 400
    assert client.get("/api/file", params={"path": "../../etc/passwd"}).status_code == 400
    assert client.get("/api/search", params={"q": "supersecret"}).json() == []
    SCRIPT[:] = [[("read_file", {"path": ".env"})], [("run_command", {"command": "cat .env"})], "ok"]
    SEEN.clear()
    session, asked = run(client, "read the env")
    assert asked == []
    assert "supersecret" not in json.dumps(SEEN)
    assert [e["state"] for e in session["events"] if e["type"] == "tool"].count("failed") == 2


def test_guard_rules():
    for bad in ["type .env", "cat ./.env.local", "cat ~/.ssh/id_rsa", "printenv", "cmdkey /list"]:
        with pytest.raises(guard.Denied):
            guard.check_command(bad)
    assert guard.check_command("rm -rf build")
    assert guard.check_command("winget install Git.Git")
    assert not guard.check_command("npm test")
    assert not guard.check_command("cp .env.example sample")
    assert not guard.is_secret(".env.example") and guard.is_secret("config/.env.production")
    assert "hunter2" not in guard.redact("postgres://u:hunter2@localhost/db")


def test_write_needs_approval_and_runs_code(env):
    client, project, _ = env
    SCRIPT[:] = [[("write_file", {"path": "hello.py", "content": "print('hi from agent')\n"})],
                 [("run_command", {"command": f'"{sys.executable}" hello.py', "kind": "test"})], "Verified."]
    session, asked = run(client, "make hello")
    assert [a["category"] for a in asked] == ["file", "command"]
    assert (project / "hello.py").read_text().startswith("print")
    done = next(e for e in session["events"] if e["type"] == "command_done")
    assert done["code"] == 0 and "hi from agent" in done["output"]


def test_denied_write_does_nothing(env):
    client, project, _ = env
    SCRIPT[:] = [[("write_file", {"path": "no.txt", "content": "x"})], "ok"]
    run(client, "write", decide="deny")
    assert not (project / "no.txt").exists()


def test_images_vision_and_blind_model(env):
    client, _, _ = env
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), "navy").save(buf, "PNG")
    image = client.post("/api/upload", json={"data": base64.b64encode(buf.getvalue()).decode()}).json()["id"]
    SCRIPT[:] = ["A navy rectangle."]
    SEEN.clear()
    run(client, "describe", images=[image])
    assert "image_url" in json.dumps(SEEN[-1])
    SEEN.clear()
    session, _ = run(client, "describe", images=[image], model="blind-model")
    assert SEEN == [] and any(e["type"] == "need_vision" for e in session["events"])


def test_browser_check_and_compare(env):
    client, project, _ = env
    (project / "index.html").write_text("<body style='margin:0'><div style='width:900px;height:50px'>wide</div><img src=nope.png></body>")
    web = serve_static(project)
    results = client.post("/api/browser", json={"url": web + "/index.html"}).json()
    mobile = next(r for r in results if r["viewport"] == "mobile")
    assert mobile["horizontal_overflow"] and mobile["broken_images"] == ["nope.png"]
    desktop = next(r for r in results if r["viewport"] == "desktop")
    ref = client.post("/api/upload", json={"data": desktop["image"]}).json()["id"]
    SCRIPT[:] = [[("compare_with_reference", {"url": web + "/index.html", "reference_id": ref})], "close"]
    session, _ = run(client, "compare", mode="design")
    assert any(e["type"] == "screenshot" and "Comparison" in e["label"] for e in session["events"])


def serve_static(folder):
    from fastapi.staticfiles import StaticFiles
    app = FastAPI()
    app.mount("/", StaticFiles(directory=folder))
    return serve(app)


def test_stop_and_sessions_persist(env):
    client, _, _ = env
    SCRIPT[:] = [[("write_file", {"path": "later.txt", "content": "x"})]]
    sid = client.post("/api/sessions", json={}).json()["id"]
    client.post(f"/api/sessions/{sid}/send", json={"text": "wait", "model": "test-model"})
    for _ in range(100):
        if client.get(f"/api/sessions/{sid}").json()["approvals"]:
            break
        time.sleep(0.05)
    client.post(f"/api/sessions/{sid}/stop")
    time.sleep(0.5)
    s = client.get(f"/api/sessions/{sid}").json()
    assert not s["busy"] and any(e.get("text") == "Stopped." for e in s["events"])
    SCRIPT[:] = ["continued"]
    client.post(f"/api/sessions/{sid}/send", json={"text": "continue", "model": "test-model"})
    time.sleep(1)
    assert "wait" in json.dumps(SEEN[-1])


def test_memory_git_terminal(env):
    client, project, url = env
    client.post("/api/memory", json={"note": "use tabs"})
    SCRIPT[:] = ["ok"]
    SEEN.clear()
    run(client, "hi")
    assert "use tabs" in SEEN[0]["messages"][0]["content"]
    client.post("/api/git/init")
    from agent_app import workspace as ws
    ws.git(str(project), "config", "user.email", "a@b.c")
    ws.git(str(project), "config", "user.name", "t")
    r = client.post("/api/git/commit", json={"message": "first"}).json()
    assert "output" in r, r
    out = r["output"]
    assert "Left out protected files: .env" in out
    assert ".env" not in ws.git(str(project), "ls-files")[1].split()

    async def terminal():
        import websockets
        async with websockets.connect(url.replace("http", "ws") + "/ws/terminal?token=t0ken", proxy=None) as sock:
            await sock.send(json.dumps({"data": "echo term-$((40+2))\r"}))
            seen = ""
            while "term-42" not in seen:
                seen += json.loads(await asyncio.wait_for(sock.recv(), 10))["data"]

    asyncio.run(terminal())


def test_fallback_keys_and_models(env, monkeypatch):
    """Primary fails -> backup key -> fallback model; private fields are not forwarded across providers."""
    client, _, _ = env
    bad = FastAPI()
    used = []

    @bad.get("/v1/models")
    def m():
        return {"data": [{"id": "broken"}]}

    @bad.post("/v1/chat/completions")
    def c(request: Request):
        used.append(request.headers.get("authorization"))
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": "rate limited " + str(used[-1])}, 429)

    url = serve(bad) + "/v1"
    for key in ("first-key", "second-key"):
        r = client.post("/api/providers", json={"id": "bad", "name": "Broken", "base_url": url, "key": key})
        assert r.status_code == 200, r.text
    state = client.put("/api/fallbacks", json={"items": [{"provider": "gateway", "model": "test-model"}]}).json()
    assert next(p for p in state["providers"] if p["id"] == "bad")["keys"] == 2
    assert "first-key" not in json.dumps(state)
    SCRIPT[:] = ["from the fallback"]
    session, _ = run(client, "hello", model="broken", provider="bad")
    assert {"Bearer first-key", "Bearer second-key"} <= set(used)
    texts = [e.get("text", "") for e in session["events"]]
    assert "from the fallback" in texts and any("Answered by fallback" in t for t in texts)
    assert "first-key" not in json.dumps(session) and "second-key" not in json.dumps(session)
    client.put("/api/fallbacks", json={"items": []})
    session, _ = run(client, "hello", model="broken", provider="bad")
    assert any(e["type"] == "error" and "All models failed" in e["message"] for e in session["events"])
    r = client.post("/api/providers", json={"id": "x", "name": "x", "base_url": "http://example.com/v1", "key": "k"})
    assert r.status_code == 400
    r = client.post("/api/providers", json={"id": "x", "name": "x", "base_url": url, "headers": {"X-Api-Key": "k"}})
    assert r.status_code == 400


def test_master_key_env_only_for_local_gateway(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setenv("LITELLM_MASTER_KEY", "master-123")
    providers = client.get("/api/state").json()["providers"]
    assert next(p for p in providers if p["id"] == "gateway")["keys"] == 1
    assert "master-123" not in json.dumps(providers)
    assert "LITELLM_MASTER_KEY" not in guard.clean_env()


def test_backup_line_endings_and_delete_off(env):
    client, project, _ = env
    (project / "win.txt").write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\n")
    SCRIPT[:] = [[("edit_file", {"path": "win.txt", "old": "one\ntwo", "new": "one\nthree"})],
                 [("delete_file", {"path": "win.txt"})], "ok"]
    session, asked = run(client, "edit")
    assert (project / "win.txt").read_bytes() == b"\xef\xbb\xbfone\r\nthree\r\n"
    assert len(list((project / ".agent-backups").glob("*win.txt.bak"))) == 1
    assert len(asked) == 1  # delete is off by default, so it never even asks
