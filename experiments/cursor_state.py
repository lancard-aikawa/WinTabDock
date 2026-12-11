"""When the mouse cursor has vanished over a docked window: read the dock's shared cursor state.

    python experiments/cursor_state.py

Attaches this thread to the thread of the window titled "WinTabDock" for a moment (the same input state the
adopted windows share), reads the ShowCursor show count and GetCursorInfo, then detaches.
A count below 0 means some attached thread hid the cursor (ShowCursor(FALSE)); a count of 0 with the cursor
still gone points to the cursor shape (SetCursor(NULL)) or something else. Standard library only. 2026-12-11.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

u = ctypes.WinDLL("user32", use_last_error=True)
k = ctypes.WinDLL("kernel32")
u.ShowCursor.argtypes = [wintypes.BOOL]
u.FindWindowW.restype = wintypes.HWND
u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u.CreateWindowExW.restype = wintypes.HWND
u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                              wintypes.HINSTANCE, ctypes.c_void_p]


class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hCursor", wintypes.HANDLE),
                ("pt", wintypes.POINT)]


def count() -> int:
    n = u.ShowCursor(True)
    u.ShowCursor(False)
    return n - 1


def main() -> int:
    title = next((a for a in sys.argv[1:] if not a.startswith("--")), "WinTabDock")
    dock = u.FindWindowW(None, title)
    if not dock:
        print(f"no window titled {title!r}")
        return 1
    tid = u.GetWindowThreadProcessId(dock, None)
    u.CreateWindowExW(0, "STATIC", "cursor_state", 0, 0, 0, 1, 1, None, None, None, None)  # a queue of our own
    me = k.GetCurrentThreadId()
    if not u.AttachThreadInput(me, tid, True):
        print(f"AttachThreadInput failed ({ctypes.get_last_error()})")
        return 1
    try:
        n = count()
        ci = CURSORINFO(ctypes.sizeof(CURSORINFO))
        u.GetCursorInfo(ctypes.byref(ci))
        print(f"dock thread {tid}: shared show count {n}  "
              f"(cursor showing: {bool(ci.flags & 1)}, handle: {ci.hCursor or 'NULL'})")
        if n < 0:
            print("-> a docked window's thread hid the cursor with ShowCursor(FALSE)")
        elif not ci.hCursor:
            print("-> show count is fine; the cursor shape is NULL (someone called SetCursor(NULL))")
    finally:
        u.AttachThreadInput(me, tid, False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
