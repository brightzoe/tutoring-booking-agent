"""在独立控制台窗口中运行 CLI 并同步写入输出文件（供 A3 截图与证据同一次运行使用）。"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

COLS = int(os.environ.get("CAPTURE_COLS", "60"))
ROWS = int(os.environ.get("CAPTURE_ROWS", "17"))
FONT_HEIGHT = int(os.environ.get("CAPTURE_FONT", "30"))


class COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class SMALL_RECT(ctypes.Structure):
    _fields_ = [
        ("Left", ctypes.c_short),
        ("Top", ctypes.c_short),
        ("Right", ctypes.c_short),
        ("Bottom", ctypes.c_short),
    ]


class CONSOLE_FONT_INFOEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("nFont", ctypes.c_ulong),
        ("dwFontSize", COORD),
        ("FontFamily", ctypes.c_ulong),
        ("FontWeight", ctypes.c_ulong),
        ("FaceName", ctypes.c_wchar * 32),
    ]


def configure_console(title: str) -> None:
    k32 = ctypes.windll.kernel32
    k32.SetConsoleTitleW(title)
    k32.SetConsoleOutputCP(65001)
    handle = k32.GetStdHandle(-11)
    info = CONSOLE_FONT_INFOEX()
    info.cbSize = ctypes.sizeof(CONSOLE_FONT_INFOEX)
    k32.GetCurrentConsoleFontEx(handle, False, ctypes.byref(info))
    info.dwFontSize = COORD(0, FONT_HEIGHT)
    info.FontFamily = 54
    info.FontWeight = 400
    info.FaceName = "Consolas"
    k32.SetCurrentConsoleFontEx(handle, False, ctypes.byref(info))
    k32.SetConsoleWindowInfo(handle, True, ctypes.byref(SMALL_RECT(0, 0, COLS - 1, ROWS - 1)))
    k32.SetConsoleCursorPosition(handle, COORD(0, 0))
    k32.SetConsoleScreenBufferSize(handle, COORD(COLS, ROWS))


def main() -> None:
    out_file = Path(sys.argv[1])
    title = sys.argv[2]
    cwd = sys.argv[3]
    lines = json.loads(sys.argv[4])
    command = sys.argv[5:]

    configure_console(title)
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"

    result = subprocess.run(
        command,
        cwd=cwd,
        input=("\n".join(lines) + "\n").encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
    )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_bytes(result.stdout.replace(b"\r\n", b"\n"))
    sys.stdout.buffer.write(result.stdout)
    sys.stdout.buffer.flush()
    time.sleep(0.5)
    Path(str(out_file) + ".done").write_text(str(result.returncode), encoding="utf-8")
    time.sleep(60)


if __name__ == "__main__":
    main()
