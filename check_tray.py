# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""通知領域に隠れるツール (NodeBoard の「残す」など) のタブを確かめる。

    uv run check_tray.py

架空のアプリ (TrayApp.exe) を一時フォルダに作って 2 つ動かす。× で窓を隠して動き続け、隣に show-<pid> が置かれると
窓を出し直す (トレイの「表示」の代わり)。人のツールは使わない。控えと前回のタブは WINTABDOCK_HOME で一時フォルダへ向ける。
  1. 選んでいないタブを閉じると、先にそのタブを選ぶ (閉じる前の問いが見えるように)
  2. ツールが自分で窓を隠したら、タブを外す。窓は元の作り (所有者なし・題名の枠あり) で隠れたまま
  3. 窓を出し直すと、自動取り込みでまたタブになる
  4. タブの切り替え・ドックの最小化でドックが隠したものは外さない
  5. 選んでいないタブのツールが自分で窓を出したら、そのタブを選ぶ (隠し直さない)
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
ROOT = Path(__file__).resolve().parent

# × で隠れる・合図のファイルで出し直す・quit で終わる WinForms のアプリ
TRAY_APP = r"""
using System; using System.IO; using System.Windows.Forms; using System.Diagnostics;
public static class P {
  [STAThread] public static void Main() {
    var dir = Path.GetDirectoryName(Process.GetCurrentProcess().MainModule.FileName);
    var pid = Process.GetCurrentProcess().Id;
    var f = new Form { Text = "tray app " + pid, Width = 420, Height = 280 };
    f.Controls.Add(new Label { Text = "tray app (x hides)", Left = 20, Top = 20, AutoSize = true });
    bool quitting = false;
    f.FormClosing += (s, e) => { if (!quitting) { e.Cancel = true; f.Hide(); } };
    var t = new Timer { Interval = 200 };
    t.Tick += (s, e) => {
      var show = Path.Combine(dir, "show-" + pid);
      if (File.Exists(show)) { File.Delete(show); f.Show(); }
      if (File.Exists(Path.Combine(dir, "quit"))) { quitting = true; Application.Exit(); }
    };
    t.Start();
    Application.Run(f);
  }
}
"""
# Windows PowerShell 5.1 で読ませるので ASCII だけ
BUILD_PS1 = """param([string]$src, [string]$out)
$ErrorActionPreference = "Stop"
Add-Type -TypeDefinition (Get-Content -Raw $src) -OutputAssembly $out -OutputType WindowsApplication -ReferencedAssemblies System.Windows.Forms
"""

with tempfile.TemporaryDirectory(prefix="wtd-tray-", ignore_cleanup_errors=True) as tmp:
    tmp = Path(tmp)
    app = tmp / "app"
    app.mkdir()
    (tmp / "TrayApp.cs").write_text(TRAY_APP, encoding="utf-8")
    (tmp / "build.ps1").write_text(BUILD_PS1.replace("\n", "\r\n"), encoding="ascii")
    exe = app / "TrayApp.exe"
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp / "build.ps1"),
                    str(tmp / "TrayApp.cs"), str(exe)], check=True, timeout=120)
    home = tmp / "home"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "WINTABDOCK_HOME": str(home), "WINTABDOCK_TRAY_EXE": str(exe)}
    try:
        out = subprocess.run([sys.executable, str(ROOT / "wintabdock.py"), "--selftest", "tray-check"], cwd=ROOT,
                             capture_output=True, text=True, encoding="utf-8", env=env, timeout=180)
    finally:
        (app / "quit").write_text("", encoding="utf-8")  # 途中で落ちても架空のアプリを残さない
        time.sleep(1)
    print(out.stdout.strip() or out.stderr.strip()[-1500:])
    if out.stderr.strip() and "Traceback" in out.stderr:
        print(out.stderr.strip()[-1500:])
    ok = "FAIL" not in out.stdout and "PASS" in out.stdout and "中止:" not in out.stdout
    sys.exit(0 if ok else 1)
