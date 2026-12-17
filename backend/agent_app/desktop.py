"""open_application: VS Code, Explorer and the default browser, without running arbitrary commands."""
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from .guard import Denied, clean_env


def open_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise Denied("A valid http(s) address is required.")
    if not webbrowser.open(url):
        return "Windows did not accept the request to open the browser."
    return "The browser launch request was accepted."


def vscode_path():
    for base, parts in (("LOCALAPPDATA", ("Programs",)), ("ProgramFiles", ())):
        if os.environ.get(base):
            exe = Path(os.environ[base], *parts, "Microsoft VS Code", "Code.exe")
            if exe.is_file():
                return str(exe)
    return None if sys.platform == "win32" else shutil.which("code")


def open_folder(app, target):
    if app == "vscode":
        exe = vscode_path()
        if not exe:
            raise Denied("VS Code was not found on this computer.")
        args = [exe, "--new-window", str(target)]
    elif app == "explorer":
        if not target.is_dir():
            raise Denied("Explorer needs a folder.")
        args = ["explorer.exe" if sys.platform == "win32" else "xdg-open", str(target)]
    else:
        raise Denied("Supported applications: vscode, explorer, browser.")
    try:
        process = subprocess.Popen(args, env=clean_env())
    except OSError as e:
        raise Denied(f"Could not start {app}: {e}") from e
    return f"Launch started for {app} (process {process.pid}): {target}"
