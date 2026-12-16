"""Start the packaged Windows app and confirm the window, engine and terminal work."""
import os
import subprocess
import time

from playwright.sync_api import sync_playwright

exe = os.path.abspath("app/release/win-unpacked/Agent Studio.exe")
app = subprocess.Popen([exe, "--remote-debugging-port=9333"])
try:
    with sync_playwright() as pw:
        page = None
        for _ in range(120):
            try:
                browser = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
                page = next(p for c in browser.contexts for p in c.pages if "index.html" in p.url)
                break
            except Exception:
                time.sleep(0.5)
        assert page, "application window never appeared"
        page.wait_for_selector(".titlebar", timeout=60000)
        page.locator(".xterm-helper-textarea").focus()
        page.keyboard.type("echo smoke-$((40+2))")
        page.keyboard.press("Enter")
        page.wait_for_function("document.querySelector('.xterm-rows').innerText.includes('smoke-42')", timeout=30000)
        page.screenshot(path="app-on-windows.png")
        print("PASS: packaged app started and its terminal ran a command")
finally:
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)
