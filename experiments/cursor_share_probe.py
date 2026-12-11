"""Does making a window of another process owned by the dock share the cursor show count (ShowCursor)?

Reproduces "the mouse cursor disappears in VS Code inside the dock until WinTabDock quits" (2026-12-11).
Three processes each own one window: dock, vscode (stand-in), console (stand-in for a terminal that calls
ShowCursor(FALSE) while typing). The dock sets itself as owner of the others, like WinTabDock.adopt().
The show count of a thread is read by ShowCursor(TRUE) then ShowCursor(FALSE) on that thread.

Runs on a hidden desktop (experiments/hidden_desktop.py); pass --here to run on your screen.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import hidden_desktop  # noqa: E402

u = ctypes.WinDLL("user32", use_last_error=True)
k = ctypes.WinDLL("kernel32", use_last_error=True)
u.CreateWindowExW.restype = wintypes.HWND
u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                              wintypes.HINSTANCE, ctypes.c_void_p]
u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
u.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u.ShowCursor.argtypes = [wintypes.BOOL]
u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
u.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]

WM_APP = 0x8000
GWLP_HWNDPARENT = -8
CMDS = {"hide": 1, "show": 2, "count": 3, "own": 4, "quit": 5}


def child(title: str) -> None:
    """One window on its own thread; commands come on stdin and run on the window's thread."""
    hwnd = u.CreateWindowExW(0, "STATIC", title, 0x10CF0000, 100, 100, 400, 300, None, None, None, None)
    tid = k.GetCurrentThreadId()

    def reader() -> None:
        for line in sys.stdin:
            name, *arg = line.split()
            u.PostThreadMessageW(tid, WM_APP + CMDS[name], 0, int(arg[0]) if arg else 0)

    print(f"hwnd {hwnd}", flush=True)
    threading.Thread(target=reader, daemon=True).start()
    msg = wintypes.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        code = msg.message - WM_APP
        if code == CMDS["hide"]:
            print(f"ok {u.ShowCursor(False)}", flush=True)
        elif code == CMDS["show"]:
            print(f"ok {u.ShowCursor(True)}", flush=True)
        elif code == CMDS["count"]:
            n = u.ShowCursor(True)
            u.ShowCursor(False)
            print(f"ok {n - 1}", flush=True)
        elif code == CMDS["own"]:  # lParam: hwnd to own (0 high bits: hwnd fits), wParam unused
            target, owner = divmod(msg.lParam, 1 << 32)
            u.SetWindowLongPtrW(target, GWLP_HWNDPARENT, owner)
            print("ok 0", flush=True)
        elif code == CMDS["quit"]:
            print("ok 0", flush=True)
            return
        else:
            u.DispatchMessageW(ctypes.byref(msg))


class Proc:
    def __init__(self, title: str) -> None:
        self.title = title
        self.p = subprocess.Popen([sys.executable, __file__, "--child", title], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self.hwnd = int(self.p.stdout.readline().split()[1])

    def do(self, name: str, arg: int = 0) -> int:
        self.p.stdin.write(f"{name} {arg}\n")
        self.p.stdin.flush()
        return int(self.p.stdout.readline().split()[1])

    def own(self, target: "Proc", owner: int) -> None:
        self.do("own", (target.hwnd << 32) | owner)

    def end(self) -> None:
        self.do("quit")
        self.p.wait(5)


def scenario(owned: bool) -> dict[str, int]:
    dock, code, con = Proc("dock"), Proc("vscode"), Proc("console")
    r = {}
    if owned:
        dock.own(code, dock.hwnd)
        dock.own(con, dock.hwnd)
    r["vscode at start"] = code.do("count")
    con.do("hide")  # the terminal hides the pointer while typing
    r["vscode after console hid the cursor"] = code.do("count")
    r["dock after console hid the cursor"] = dock.do("count")
    con.p.kill()  # the console closes (or is hidden) before it shows the pointer again
    con.p.wait(5)
    r["vscode after console exited"] = code.do("count")
    if owned:
        dock.own(code, 0)  # WinTabDock releases the window (quit)
        r["vscode after dock released it"] = code.do("count")
    dock.end()
    r["vscode after dock exited"] = code.do("count")
    code.end()
    return r


def scenario_alive() -> dict[str, int]:
    """The console stays alive (its tab is just not selected) and never shows the pointer again."""
    dock, code, con = Proc("dock"), Proc("vscode"), Proc("console")
    r = {}
    dock.own(code, dock.hwnd)
    dock.own(con, dock.hwnd)
    con.do("hide")
    r["vscode after console hid the cursor"] = code.do("count")
    code.do("show")  # VS Code itself cannot fix it with one balanced show/hide of its own...
    code.do("hide")
    r["vscode after its own show+hide"] = code.do("count")
    dock.own(con, 0)  # releasing only the console tab
    r["vscode after dock released the console"] = code.do("count")
    dock.own(con, dock.hwnd)
    r["vscode after the console was adopted again"] = code.do("count")
    dock.own(code, 0)
    dock.own(con, 0)
    dock.end()  # WinTabDock quits: every window released
    r["vscode after dock quit"] = code.do("count")
    con.end()
    code.end()
    return r


def main() -> int:
    runs = [("no owner (control)", lambda: scenario(False)), ("owned by the dock (like adopt)", lambda: scenario(True)),
            ("owned, console stays alive", scenario_alive)]
    for title, run in runs:
        print(f"-- {title}")
        for key, n in run().items():
            print(f"   {key:44s} show count {n:3d}{'   <- cursor hidden' if n < 0 else ''}")
    return 0


if __name__ == "__main__":
    if "--child" in sys.argv:
        child(sys.argv[-1])
        sys.exit(0)
    if "--here" not in sys.argv and not hidden_desktop.inside():
        print(f"running on a hidden desktop ({hidden_desktop.NAME}); --here to run on your screen", flush=True)
        sys.exit(hidden_desktop.rerun_inside())
    sys.exit(main())
