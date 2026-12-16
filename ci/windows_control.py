"""Real Windows check: open Notepad, type English and Devanagari text with the agent's own code, read it back."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from agent_app import computer  # noqa: E402

png, size = computer.screenshot()
print("screenshot", size, len(png), "bytes")
subprocess.Popen(["notepad.exe"])
time.sleep(4)
titles = [t for t in computer.windows() if "Notepad" in t]
print("windows:", titles)
computer.perform("focus_window", {"title": "Notepad"})
computer.perform("click", {"x": size[0] // 2, "y": size[1] // 2})
text = "Agent Studio नमस्ते 123"
computer.perform("hotkey", {"keys": "ctrl+a"})
computer.perform("type", {"text": text})
computer.perform("hotkey", {"keys": "ctrl+a"})
computer.perform("hotkey", {"keys": "ctrl+c"})
got = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                     capture_output=True).stdout.decode("utf-8", "replace").strip()
print("read back:", got.encode("unicode_escape"))
subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True)
assert got == text, "typed text did not match"
print("PASS")
