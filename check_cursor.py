"""取り込んだ窓どうしで共有するマウスカーソルの表示数を、タブの切り替えで 0 に戻すかを確かめる。  uv run check_cursor.py [--here]

ふだんは人の画面に出ない別のデスクトップで流す (--here で人の画面)。
持ち主をドックにすると、相手のスレッドとドックのスレッドの入力の状態がつながり、ShowCursor の表示数が共有される。
Windows Terminal は「入力中にポインターを非表示」で打鍵中に表示数を下げ、マウスが自分の上で動くか自分が
アクティブになるまで戻さない。そのまま VS Code のタブに切り替えると、VS Code の上でもカーソルが消え、ドックを
終えるまで戻らなかった (2026-12-11、別の PC で何度か)。
ここでは Terminal の代わりに、表示数を下げ・上げする窓 (experiments/cursor_share_probe.py の子) を使う。
本物の Terminal は、合成した打鍵 (keybd_event) を受け取らなかったので試せていない。"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "experiments"))
import hidden_desktop  # noqa: E402

if "--here" not in sys.argv and not hidden_desktop.inside():
    print(f"人の画面に出ない別のデスクトップ ({hidden_desktop.NAME}) で流す (人の画面で流すなら --here)", flush=True)
    sys.exit(hidden_desktop.rerun_inside())

SP = Path(tempfile.mkdtemp(prefix="wtd-cursor-"))
os.environ["WINTABDOCK_HOME"] = str(SP)

import wintabdock as w  # noqa: E402
from cursor_share_probe import Proc  # noqa: E402

results = []


def check(name, ok, extra=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({extra})" if extra and not ok else ""), flush=True)


def pump(dock, seconds=0.3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        dock.root.update()
        time.sleep(0.01)


def run(fix: bool) -> None:
    code, term = Proc("vscode-standin"), Proc("terminal-standin")
    d = w.Dock([], {"auto_adopt": False, "restore_session": False},
               session_path=SP / f"s{fix}.json", prefs_path=SP / f"p{fix}.json")
    d.root.geometry("1000x700+60+60")
    if not fix:
        d.balance_cursor = lambda: None
    label = "" if fix else " (balance_cursor を止めると)"
    try:
        pump(d)
        tcode = d.adopt("code", code.hwnd)
        tterm = d.adopt("term", term.hwnd)
        pump(d)
        term.do("hide")  # Terminal で打った
        n = code.do("count")
        if fix:
            check("取り込んだ窓どうしで表示数を共有している (Terminal 役が下げると VS Code 役も -1)", n == -1, f"{n}")
        d.select(tcode)
        pump(d)
        n = code.do("count")
        if not fix:
            check("VS Code のタブに切り替えてもカーソルが消えたまま (この試験が症状を見分ける)" + label, n == -1, f"{n}")
            return
        check("VS Code のタブに切り替えると表示数が 0 に戻る", n == 0, f"{n}")
        d.select(tterm)
        pump(d)
        term.do("show")  # マウスが Terminal の上で動いた
        n = code.do("count")
        check("Terminal 役が自分で戻すと、ドックが上げた分だけ 1 になる", n == 1, f"{n}")
        d.select(tcode)
        pump(d)
        check("次にタブを切り替えると、ドックが上げた分を下げ返して 0", code.do("count") == 0 and d._cursor_lift == 0,
              f"{code.do('count')}, lift {d._cursor_lift}")
        d.select(tterm)
        pump(d)
        term.do("hide")
        n = code.do("count")
        check("下げ返したあとは、Terminal の打鍵中の非表示がまた効く (-1)", n == -1, f"{n}")
        term.do("show")
        d.select(tterm)  # Terminal のタブを選び直しても、表示数を勝手に上げない (隠れていないので)
        pump(d)
        check("表示数が 0 のときは、タブを切り替えても何もしない", code.do("count") == 0 and d._cursor_lift == 0)
    finally:
        for t in list(d.tabs):
            d.release(t)
        d.root.destroy()
        term.end()
        code.end()


try:
    if "--nofix" in sys.argv:
        run(fix=False)
        sys.exit(0 if all(results) else 1)
    # 止めた回は別のプロセスで流す (1 つのプロセスでドックを 2 つ作ると、1 つ目の Tk の時計が残って雑音を出す)
    out = subprocess.run([sys.executable, __file__, "--nofix"], capture_output=True, text=True, encoding="utf-8")
    for line in out.stdout.splitlines():
        if line.startswith(("PASS ", "FAIL ")):
            print(line, flush=True)
            results.append(line.startswith("PASS "))
    if not out.stdout.strip():
        check("balance_cursor を止めた回が動いた", False, out.stderr[-800:])
    run(fix=True)
finally:
    print(f"\n{sum(results)}/{len(results)} PASS", flush=True)
sys.exit(0 if all(results) else 1)
