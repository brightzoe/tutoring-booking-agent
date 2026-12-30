"""启动控制台窗口运行指定 CLI 会话，抓取窗口截图并返回同一运行的完整输出。"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
HELPER = ROOT / "tests" / "console_tee.py"
TITLE = "tutoring-booking-agent - A3 core"

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


def run_in_console(lines: list[str], command: list[str], cwd: Path, out_path: Path, image_path: Path) -> str:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = Path(str(out_path) + ".done")
    for path in (out_path, done):
        if path.exists():
            path.unlink()
    user32 = ctypes.windll.user32
    conhost = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "conhost.exe")
    conhost = str(Path(os.environ.get("SystemRoot", r"C://Windows")) / "System32" / "conhost.exe")
    args = [
        conhost,
        sys.executable,
        str(HELPER),
        str(out_path),
        TITLE,
        str(cwd),
        json.dumps(lines, ensure_ascii=False),
        *command,
    ]
    proc = subprocess.Popen(args, creationflags=subprocess.CREATE_NEW_CONSOLE)
    hwnd = 0
    for _ in range(120):
        hwnd = user32.FindWindowW(None, TITLE)
        if hwnd:
            break
        time.sleep(0.25)
    if not hwnd:
        proc.terminate()
        raise RuntimeError("控制台窗口未出现")
    deadline = time.time() + 180
    while not done.exists():
        if time.time() > deadline:
            proc.terminate()
            raise TimeoutError("A3 控制台运行超时")
        time.sleep(0.5)
    time.sleep(0.8)
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.8)
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    from PIL import ImageGrab

    bounds = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(bounds), ctypes.sizeof(bounds)) == 0:
        rect = bounds
    image = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom))
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(image_path)
    user32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(0.5)
    if proc.poll() is None:
        proc.terminate()
    return out_path.read_text(encoding="utf-8")


def run_a3(session: str, prompt: str, now: str, out_path: Path, image_path: Path) -> str:
    command = [sys.executable, "-u", "main.py", "--session", session, "--now", now]
    return run_in_console([prompt, "y", "exit"], command, SRC, out_path, image_path)
