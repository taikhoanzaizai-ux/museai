"""Launcher script for Muse Studio Pro: starts FastAPI server and opens Desktop App Window."""
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn
from backend.app import app

HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("MUSE_PORT", "8765"))


def is_port_open(port: int) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=0.4):
            return True
    except OSError:
        return False


def is_muse_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/skills", timeout=1.0) as r:
            return r.status == 200
    except Exception:
        return False


def find_free_port(start: int) -> int:
    for p in range(start, start + 35):
        if not is_port_open(p):
            return p
    return start


def launch_browser_window(url: str) -> None:
    browsers = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for b in browsers:
        if Path(b).exists():
            try:
                subprocess.Popen([b, f"--app={url}", "--window-size=1420,880"])
                return
            except Exception:
                pass
    webbrowser.open(url)


def open_when_ready(port: int) -> None:
    deadline = time.time() + 25.0
    while time.time() < deadline:
        if is_port_open(port):
            time.sleep(0.3)
            launch_browser_window(f"http://{HOST}:{port}")
            return
        time.sleep(0.25)


if __name__ == "__main__":
    no_browser = "--no-browser" in sys.argv

    # 1. If Muse Studio Pro is already running on DEFAULT_PORT, just open its window!
    if is_port_open(DEFAULT_PORT) and is_muse_running(DEFAULT_PORT):
        url = f"http://{HOST}:{DEFAULT_PORT}"
        print(f"Muse Studio Pro da chay san tai {url} — dang mo cua so ung dung...")
        if not no_browser:
            launch_browser_window(url)
        sys.exit(0)

    # 2. Otherwise pick DEFAULT_PORT (or next free port if busy by another app)
    port = find_free_port(DEFAULT_PORT)
    url = f"http://{HOST}:{port}"

    if not no_browser:
        threading.Thread(target=open_when_ready, args=(port,), daemon=True).start()

    print("====================================================")
    print(f"  MUSE STUDIO PRO dang chay tai: {url}")
    print("  Giu cua so nay mo khi su dung phan mem.")
    print("====================================================")
    server = uvicorn.Server(uvicorn.Config(
        app, host=HOST, port=port, log_level="info", use_colors=False
    ))

    def restart_after_update():
        server.should_exit = True

    app.state.restart_after_update = restart_after_update
    server.run()
    if getattr(app.state, "update_pending", False):
        env = dict(os.environ, MUSE_PORT=str(port))
        subprocess.Popen(
            [sys.executable, str(ROOT / "run_server.py"), "--no-browser"],
            cwd=ROOT,
            env=env,
        )
