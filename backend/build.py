"""Bundle the engine into backend/dist/agent-backend with PyInstaller."""
import sys

import PyInstaller.__main__

args = ["run_backend.py", "--name", "agent-backend", "--noconfirm", "--clean", "--console",
        "--collect-all", "playwright", "--collect-submodules", "uvicorn", "--collect-submodules", "websockets",
        "--collect-submodules", "agent_app"]
if sys.platform == "win32":
    args += ["--collect-all", "winpty", "--collect-submodules", "keyring", "--collect-submodules", "pygetwindow"]
PyInstaller.__main__.run(args)
