"""Tool schemas offered to the model and their implementations."""
import asyncio
import base64
import socket
import sqlite3
import uuid

from . import browser, computer, desktop, workspace as ws
from .guard import Denied, check_command, redact, safe_path


def T(_tool, _desc, **props):
    required = [k for k, v in props.items() if not v.pop("optional", False)]
    return {"type": "function", "function": {"name": _tool, "description": _desc,
            "parameters": {"type": "object", "properties": props, "required": required}}}


S = lambda d="", **k: {"type": "string", "description": d, **k}
N = lambda d="", **k: {"type": "number", "description": d, **k}
B = lambda d="", **k: {"type": "boolean", "description": d, **k}

PROJECT_TOOLS = [
    T("update_plan", "Show the user your plan and progress.", steps={"type": "array", "items": {
        "type": "object", "properties": {"text": S(), "status": S("todo|doing|done")}, "required": ["text", "status"]}}),
    T("list_files", "List a project folder.", path=S("relative folder", optional=True)),
    T("read_file", "Read a text file.", path=S()),
    T("search", "Search text across the project.", query=S()),
    T("write_file", "Create or overwrite a file with full content.", path=S(), content=S()),
    T("edit_file", "Replace one exact, unique snippet in a file.", path=S(), old=S(), new=S()),
    T("delete_file", "Delete one file.", path=S()),
    T("run_command", "Run a shell command in the project root and wait for it.", command=S(),
      kind=S("command|test|build", optional=True)),
    T("start_server", "Start a long-running dev server in the background.", command=S()),
    T("server_output", "Read recent output of a background server.", id=S()),
    T("stop_server", "Stop a background server.", id=S()),
    T("check_dependencies", "Which dev tools and database servers are installed or listening."),
    T("test_database", "Check a database is reachable: a SQLite file in the project, or a local port.",
      sqlite_path=S(optional=True), port=N(optional=True)),
    T("browser_check", "Open a URL in a real browser; get screenshots, console errors, overflow and broken images.",
      url=S(), viewports={"type": "array", "items": S("desktop|tablet|mobile"), "optional": True},
      actions={"type": "array", "optional": True, "items": {"type": "object", "properties": {
          "type": S("click|fill|goto"), "selector": S(), "value": S()}, "required": ["type"]}}),
    T("compare_with_reference", "Screenshot a URL at the reference image's size and compare them visually.",
      url=S(), reference_id=S("id of an uploaded reference image")),
    T("git_status", "Show git branch and changed files."),
    T("git_diff", "Show git diff.", path=S(optional=True)),
    T("git_log", "Show the last commits and the current branch."),
    T("open_application", "Open a project folder in VS Code or Explorer, or a website in the default browser.",
      application=S("vscode|explorer|browser"), target=S("folder or file inside the project", optional=True),
      url=S("http(s) address, for browser", optional=True)),
    T("git_commit", "Stage safe files and commit.", message=S()),
    T("remember", "Save a lasting note about this project.", note=S()),
]

COMPUTER_TOOLS = [
    T("computer_screenshot", "Capture the screen. Coordinates in other computer tools refer to this image."),
    T("computer_click", "Click.", x=N(), y=N(), button=S("left|right", optional=True), double=B(optional=True)),
    T("computer_move", "Move the mouse.", x=N(), y=N()),
    T("computer_drag", "Drag from one point to another.", x=N(), y=N(), to_x=N(), to_y=N()),
    T("computer_scroll", "Scroll at a point. Positive is up.", x=N(), y=N(), amount=N()),
    T("computer_type", "Type text into the focused control.", text=S()),
    T("computer_hotkey", "Press a key or shortcut, e.g. ctrl+s, enter, alt+tab.", keys=S()),
    T("computer_open_app", "Open an application through the Start menu.", name=S()),
    T("computer_windows", "List open window titles."),
    T("computer_focus_window", "Bring a window to the front.", title=S()),
]

SENSITIVE_KEYS = {"delete", "shift+delete", "alt+f4", "win+r", "win+x", "ctrl+shift+enter"}


def data_url(png):
    return "data:image/png;base64," + base64.b64encode(png).decode()


async def execute(run, name, a):
    """Return (text result, [(label, png bytes)])."""
    root, ask = run.root, run.approve
    if name == "update_plan":
        run.session["plan"] = a["steps"]
        run.emit("plan", steps=a["steps"])
        return "Plan updated.", []
    if name == "list_files":
        return "\n".join(f["path"] + ("/" if f["dir"] else "") for f in ws.tree(root, a.get("path") or ".")) or "(empty)", []
    if name == "read_file":
        return redact(ws.read(root, a["path"])), []
    if name == "search":
        hits = ws.search(root, a["query"])
        return "\n".join(f"{h['path']}:{h['line']}: {h['text']}" for h in hits) or "No matches.", []
    if name in ("write_file", "edit_file"):
        path = safe_path(root, a["path"])
        before = ws.read(root, a["path"]) if path.exists() else ""
        if name == "edit_file":
            if before.count(a["old"]) != 1:
                return f"'old' must match exactly once (matched {before.count(a['old'])} times). Re-read the file.", []
            after = before.replace(a["old"], a["new"])
        else:
            after = a["content"]
        if run.store.settings()["review_edits"]:
            await ask("file", f"Apply changes to {a['path']}?", {"path": a["path"], "before": before, "after": after},
                      always_key="edits")
            now = ws.read(root, a["path"]) if path.exists() else ""
            if now != before:
                return "The file changed while waiting for approval. Re-read it.", []
        saved = ws.write(root, a["path"], after)
        run.emit("file_changed", path=a["path"], before=before[:200000], after=after[:200000])
        return f"Saved {a['path']}." + (f" Previous version: {saved}" if saved else ""), []
    if name == "delete_file":
        if not run.store.settings()["allow_delete"]:
            raise Denied("Deleting files is turned off in Settings.")
        path = safe_path(root, a["path"])
        if not path.is_file():
            return "No such file.", []
        await ask("file", f"DELETE {a['path']}?", {"path": a["path"], "before": ws.read(root, a["path"]), "after": ""})
        ws.backup(root, path)
        path.unlink()
        run.emit("file_changed", path=a["path"], before="", after="")
        return "Deleted.", []
    if name in ("run_command", "start_server"):
        cmd = a["command"]
        if not root:
            raise Denied("Open a project first.")
        risky = check_command(cmd)
        await ask("command", "Run this command?" if not risky else "Risky command. Run it?",
                  {"command": cmd, "background": name == "start_server", "risky": risky},
                  always_key=None if risky else "cmd:" + cmd)
        if name == "start_server":
            return await run.hub.start_server(cmd, root), []
        kind = a.get("kind") or "command"

        async def output(text):
            run.emit("output", channel=kind, text=text, transient=True)

        run.emit("output", channel=kind, text=f"\n> {cmd}\n", transient=True)
        code, out = await ws.run(cmd, root, run.store.settings()["command_timeout"], output, run.procs.append)
        run.emit("command_done", command=cmd, kind=kind, code=code, output=out[-4000:])
        return f"exit code {code}\n{out}", []
    if name == "server_output":
        return run.hub.server_output(a["id"]), []
    if name == "stop_server":
        return run.hub.stop_server(a["id"]), []
    if name == "check_dependencies":
        return str(ws.dependencies()), []
    if name == "test_database":
        if a.get("sqlite_path"):
            path = safe_path(root, a["sqlite_path"])
            if not path.is_file():
                return "SQLite file does not exist.", []
            con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
            try:
                tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
            finally:
                con.close()
            return f"Connected. Tables: {tables}", []
        with socket.socket() as sock:
            sock.settimeout(1)
            ok = sock.connect_ex(("127.0.0.1", int(a.get("port") or 5432))) == 0
        return "Port is accepting connections." if ok else "Nothing is listening on that port.", []
    if name == "browser_check":
        await run.confirm_url(a["url"])
        results = await browser.check(a["url"], a.get("viewports") or ("desktop", "tablet", "mobile"), a.get("actions"))
        images = [(f"{r['viewport']} screenshot of {a['url']}", r.pop("png")) for r in results]
        for label, png in images:
            run.emit("screenshot", label=label, image=data_url(png), url=a["url"])
        for r in results:
            problems = r["console_errors"] + [f"broken image {s}" for s in r["broken_images"]]
            if r["horizontal_overflow"]:
                problems.append("horizontal overflow: " + ", ".join(r["elements_past_right_edge"]))
            for p in problems:
                run.emit("problem", source=f"browser {r['viewport']}", message=p)
        return redact(str(results)), images
    if name == "compare_with_reference":
        ref = run.reference(a["reference_id"])
        await run.confirm_url(a["url"])
        import io
        from PIL import Image
        size = Image.open(io.BytesIO(ref)).size
        size = (min(size[0], 2560), min(size[1], 2560))
        shot = (await browser.check(a["url"], size=size))[0]["png"]
        percent, sheet = browser.compare(ref, shot)
        run.emit("screenshot", label=f"Comparison: {percent}% of pixels differ", image=data_url(sheet), url=a["url"])
        return f"{percent}% of pixels differ. See the reference | result | difference sheet.", [("comparison sheet", sheet)]
    if name == "git_status":
        return str(ws.git_status(root)), []
    if name == "git_diff":
        return ws.git_diff(root, a.get("path")) or "No changes.", []
    if name == "git_log":
        return ws.git(root, "log", "-10", "--oneline", "--decorate")[1] or "No commits.", []
    if name == "open_application":
        app = a["application"].lower()
        if app == "browser":
            await run.approve("browser", "Open this website in your browser?", {"command": a.get("url", "")})
            return desktop.open_url(a.get("url", "")), []
        return desktop.open_folder(app, safe_path(root, a.get("target") or ".")), []
    if name == "git_commit":
        await ask("command", "Commit these changes to git?", {"command": f'git commit -m "{a["message"]}"'})
        return ws.git_commit(root, a["message"])[1], []
    if name == "remember":
        run.store.run("INSERT INTO memory(project,note,created) VALUES(?,?,strftime('%s','now'))",
                      root or "", redact(a["note"])[:2000])
        return "Remembered.", []
    if name.startswith("computer_"):
        return await computer_tool(run, name[len("computer_"):], a)
    return f"Unknown tool {name}", []


async def computer_tool(run, action, a):
    if run.session["mode"] != "computer":
        raise Denied("Computer tools only work in Computer Control mode.")
    if action == "windows":
        return "\n".join(computer.windows()) or "No window list on this system.", []
    if action == "screenshot":
        await run.approve("computer", "Let the AI see your screen? Screenshots are sent to the model provider.",
                          {"action": "screenshot"}, always_key="see")
        run.emit("computer_action", description="Taking a screenshot")
        await asyncio.sleep(0.8)
        png, size = computer.screenshot()
        run.emit("screenshot", label="Screen", image=data_url(png))
        return f"Screenshot {size[0]}x{size[1]}.", [("current screen", png)]
    description = f"{action.replace('_', ' ')} {a}"
    sensitive = action == "open_app" or (action == "hotkey" and a["keys"].lower().replace(" ", "") in SENSITIVE_KEYS)
    await run.approve("computer", "Allow this action on your computer?" if not sensitive else "SENSITIVE action. Allow it?",
                      {"action": description}, always_key=None if sensitive else "control")
    run.emit("computer_action", description=description)
    await asyncio.sleep(0.8)  # the app window steps aside first
    await run.checkpoint()
    computer.perform(action, a)
    png, size = computer.screenshot()
    run.emit("screenshot", label=f"After: {action}", image=data_url(png))
    return "Action sent. Verify the result in the new screenshot before claiming success.", [("screen after action", png)]


def new_id():
    return uuid.uuid4().hex[:8]
