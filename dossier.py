"""Dossier: a job application desk that runs on your own computer.

python dossier.py              start it and open the browser
python dossier.py --install    Windows: desktop icon, start with Windows, start now
python dossier.py --uninstall  Windows: remove the icon and the automatic start
"""
import argparse
import http.client
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

if sys.version_info < (3, 9):
    sys.exit("Dossier needs Python 3.9 or newer. Get it from python.org")

from app.browser import Own
from app.db import Store
from app.server import make_server

HERE = Path(__file__).resolve().parent

# Paths go in through the environment, so odd characters in them can't break the command.
SHORTCUTS = """
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
foreach ($pair in @(@('Desktop', ''), @('Startup', ' --no-browser'))) {
  $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($pair[0])) 'Dossier.lnk'))
  $link.TargetPath = $env:DOSSIER_PY
  $link.Arguments = '"' + $env:DOSSIER_APP + '"' + $pair[1]
  $link.WorkingDirectory = $env:DOSSIER_DIR
  $link.IconLocation = $env:DOSSIER_ICON
  $link.Save()
}
"""
REMOVE = """
foreach ($place in 'Desktop', 'Startup') {
  $file = Join-Path ([Environment]::GetFolderPath($place)) 'Dossier.lnk'
  if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
}
"""


def running(port):
    """True if Dossier itself, not some other program, answers on this port."""
    try:
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        con.request("GET", "/")
        found = con.getresponse().getheader("Server", "").startswith("Dossier")
        con.close()
        return found
    except (OSError, http.client.HTTPException):
        return False


def stop(port):
    """Asks a running Dossier to close, so a new version can take over."""
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    con.request("POST", "/api/quit", headers={"X-Dossier": "1"})
    con.getresponse().read()
    con.close()
    for _ in range(40):
        if not running(port):
            return
        time.sleep(0.25)


def show(port, address):
    """Opens Dossier in its own browser window, or in the usual browser when that can't be."""
    try:
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=100)
        con.request("POST", "/api/browser/open", "{}", {"X-Dossier": "1"})
        found = con.getresponse().status == 200
        con.close()
    except (OSError, http.client.HTTPException):
        found = False
    if not found:
        webbrowser.open(address)


def powershell(script):
    windowless = Path(sys.executable).with_name("pythonw.exe")
    env = {**os.environ, "DOSSIER_PY": str(windowless if windowless.exists() else sys.executable),
           "DOSSIER_APP": str(HERE / "dossier.py"), "DOSSIER_DIR": str(HERE), "DOSSIER_ICON": str(HERE / "static" / "dossier.ico")}
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True)
    return env["DOSSIER_PY"]


def install(port):
    python = powershell(SHORTCUTS)
    print("Added a Dossier icon to your desktop. Dossier now starts with Windows.")
    if running(port):
        stop(port)
    if not running(port):
        subprocess.Popen([python, str(HERE / "dossier.py"), "--no-browser"], cwd=HERE, creationflags=0x00000008)  # detached
        for _ in range(40):
            if running(port):
                break
            time.sleep(0.25)
        else:
            sys.exit(f"Dossier didn't start. The reason should be in {HERE / 'data' / 'dossier.log'}")
    show(port, f"http://127.0.0.1:{port}")
    print("Dossier is running. You can close this window.")


def main():
    parser = argparse.ArgumentParser(description="Dossier: a job application desk that runs on your own computer")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", default=str(HERE / "data"))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--install", action="store_true", help="Windows: add a desktop icon and start with Windows")
    parser.add_argument("--uninstall", action="store_true", help="Windows: undo --install")
    args = parser.parse_args()
    if args.install or args.uninstall:
        if os.name != "nt":
            sys.exit("This part is for Windows. Here, start Dossier with ./run.sh")
        if args.install:
            return install(args.port)
        powershell(REMOVE)
        return print("Removed the desktop icon and the automatic start. Your data is still in the data folder.")

    if sys.stdout is None:  # started without a window, so messages go to a file
        Path(args.data).mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(Path(args.data) / "dossier.log", "w", encoding="utf-8", buffering=1)
    address = f"http://127.0.0.1:{args.port}"
    if running(args.port):
        print(f"Dossier is already running at {address}")
        if not args.no_browser:
            show(args.port, address)
        return
    try:
        server = make_server(Store(args.data), args.port)
    except OSError:
        sys.exit(f"Another program is using port {args.port}. Try: python dossier.py --port 8770")
    app = server.app
    app.browser = Own(app)
    app.start_timer()
    app.browser.watch()
    print(f"Dossier is running at {address}\nOnly this computer can reach it. Close this window to stop it.", flush=True)
    if not args.no_browser:
        threading.Thread(target=show, args=(args.port, address), daemon=True).start()  # it asks this server, which starts below
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.browser.quit()


if __name__ == "__main__":
    main()
