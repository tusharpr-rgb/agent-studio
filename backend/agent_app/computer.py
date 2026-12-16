"""Visible desktop control: screenshots, mouse, keyboard, windows. Every action is approved by the agent loop."""
import io
import re
import subprocess
import sys
import time

WIN = sys.platform == "win32"
MAX_WIDTH = 1400
SENSITIVE = re.compile(r"keepass|1password|bitwarden|lastpass|dashlane|password|passkey|credential manager|"
                       r"windows security|user account control|private key|\.env\b", re.I)
_scale = 1.0

if WIN:
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


class ComputerError(Exception):
    pass


def _gui():
    try:
        import pyautogui
    except (Exception, SystemExit) as e:  # some helper modules exit instead of raising
        raise ComputerError(f"Desktop control is not available on this machine: {e}") from e
    pyautogui.FAILSAFE = True  # slam the mouse into a screen corner to abort
    pyautogui.PAUSE = 0.15
    return pyautogui


def windows():
    if not WIN:
        return []
    import pygetwindow
    return [t for t in pygetwindow.getAllTitles() if t.strip()]


def foreground():
    if not WIN:
        return ""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def guard_screen():
    title = foreground()
    if SENSITIVE.search(title):
        raise ComputerError(f"Blocked: a sensitive window is in front ({title!r}). Close it to continue.")


def screenshot():
    """PNG of the primary screen, downscaled; later coordinates refer to this image."""
    global _scale
    guard_screen()
    try:
        import mss
        from PIL import Image
        with mss.mss() as sct:
            raw = sct.grab(sct.monitors[1])
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    except Exception as e:
        raise ComputerError(f"Screenshot failed: {e}") from e
    _scale = max(1.0, img.width / MAX_WIDTH)
    if _scale > 1:
        img = img.resize((MAX_WIDTH, round(img.height / _scale)))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue(), img.size


def _xy(x, y):
    return round(x * _scale), round(y * _scale)


def _type_unicode(text):
    """SendInput with KEYEVENTF_UNICODE so Hindi/Nepali and symbols type correctly."""
    from ctypes import wintypes

    class KI(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("extra", ctypes.c_size_t), ("pad", ctypes.c_byte * 8)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("ki", KI)]

    for line_no, line in enumerate(text.split("\n")):
        if line_no:
            _gui().press("enter")
        data = line.encode("utf-16-le")
        for i in range(0, len(data), 2):
            unit = int.from_bytes(data[i:i + 2], "little")
            for flags in (4, 4 | 2):
                event = INPUT(1, KI(0, unit, flags, 0, 0))
                ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT))


def perform(action, a):
    gui = _gui()
    guard_screen()
    if action == "click":
        gui.click(*_xy(a["x"], a["y"]), clicks=2 if a.get("double") else 1, button=a.get("button", "left"), duration=0.4)
    elif action == "move":
        gui.moveTo(*_xy(a["x"], a["y"]), duration=0.4)
    elif action == "drag":
        gui.moveTo(*_xy(a["x"], a["y"]), duration=0.3)
        gui.dragTo(*_xy(a["to_x"], a["to_y"]), duration=0.8, button="left")
    elif action == "scroll":
        gui.scroll(int(a["amount"]) * (120 if WIN else 1), *_xy(a["x"], a["y"]))
    elif action == "type":
        if WIN:
            _type_unicode(a["text"])
        else:
            gui.write(a["text"], interval=0.02)
    elif action == "hotkey":
        gui.hotkey(*[k.strip().lower() for k in a["keys"].split("+")])
    elif action == "open_app":
        name = a["name"]
        if re.search(r'[&|<>^"%\n;]', name):
            raise ComputerError("Invalid application name.")
        # Start-menu search works for installed apps and never elevates.
        gui.press("win")
        time.sleep(0.8)
        _type_unicode(name) if WIN else gui.write(name)
        time.sleep(1.0)
        gui.press("enter")
    elif action == "focus_window":
        if not WIN:
            raise ComputerError("Window switching is supported on Windows only.")
        import pygetwindow
        found = pygetwindow.getWindowsWithTitle(a["title"])
        if not found:
            raise ComputerError(f"No window titled like {a['title']!r}.")
        if found[0].isMinimized:
            found[0].restore()
        found[0].activate()
    else:
        raise ComputerError(f"Unknown action {action}")
    time.sleep(0.8)
