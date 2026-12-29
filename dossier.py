"""Dossier: a job application desk that runs on your own computer.

python dossier.py            start it and open its window
python dossier.py --replace  the same, but stop one that is already running first
python dossier.py --stop     stop it
"""
import argparse
import faulthandler
import http.client
import json
import os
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

# The Windows installer puts a file named "installed" next to this one. Data then lives apart from the program, so an update or a removal can't touch it.
INSTALLED = (HERE / "installed").exists() and os.environ.get("LOCALAPPDATA")
DATA = Path(INSTALLED) / "Dossier" if INSTALLED else HERE / "data"


def running(port):
    """True if Dossier itself, not some other program, answers on this port."""
    try:
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        con.connect()
        con.sock.settimeout(15)  # something is there, and a busy computer can make it slow
        con.request("GET", "/")
        found = con.getresponse().getheader("Server", "").startswith("Dossier")
        con.close()
        return found
    except (OSError, http.client.HTTPException):
        return False


def ended(pid):
    """Waits until that program has closed its files, so they can be replaced. True if it has."""
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, pid)  # only the right to wait for it
        if not handle:
            return True
        done = kernel.WaitForSingleObject(ctypes.c_void_p(handle), 30000) == 0
        kernel.CloseHandle(ctypes.c_void_p(handle))
        return done
    for _ in range(120):
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.25)
    return False


def stop(port):
    """Asks a running Dossier to close, so a new version can take over. True once none is running."""
    if not running(port):
        return True
    try:
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        con.request("POST", "/api/quit", headers={"X-Dossier": "1"})
        pid = json.loads(con.getresponse().read()).get("pid")  # 0.2 beta doesn't say
        con.close()
    except (OSError, http.client.HTTPException, ValueError):
        pid = None
    for _ in range(40):
        if not running(port):
            return ended(pid) if pid else True
        time.sleep(0.25)
    return False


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


def keep_log(folder):
    """Without a window, messages go to a file. It holds the last runs too, so that it can tell why one of them ended."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "dossier.log"
    try:
        if path.stat().st_size > 500_000:
            path.replace(folder / "dossier.old.log")
    except OSError:  # there is none yet, or another Dossier has it open
        pass
    log = open(path, "a", encoding="utf-8", buffering=1)
    log.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')}, process {os.getpid()}\n")
    return log


def main():
    parser = argparse.ArgumentParser(description="Dossier: a job application desk that runs on your own computer")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", default=str(DATA))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--stop", action="store_true", help="stop the Dossier that is running")
    parser.add_argument("--replace", action="store_true", help="stop the Dossier that is running, then start this one")
    args = parser.parse_args()
    if (args.stop or args.replace) and not stop(args.port):
        sys.exit("The Dossier that is running didn't stop")
    if args.stop:
        return

    if sys.stdout is None:  # started without a window, so messages go to a file
        sys.stdout = sys.stderr = keep_log(Path(args.data))
        faulthandler.enable(sys.stderr)  # writes down a crash that Python itself can't report
    address = f"http://127.0.0.1:{args.port}"
    if running(args.port):
        print(f"Dossier is already running at {address}")
        if not args.no_browser:
            show(args.port, address)
        return
    try:
        server = make_server(Store(args.data), args.port)
    except OSError:
        if not running(args.port):
            sys.exit(f"Another program is using port {args.port}. Try: python dossier.py --port 8770")
        print(f"Another Dossier started first, at {address}")
        if not args.no_browser:
            show(args.port, address)
        return
    app = server.app
    app.browser = Own(app)
    app.start_timer()
    app.browser.watch()
    print(f"Dossier is running at {address}\nOnly this computer can reach it. Close this window to stop it.", flush=True)
    if not args.no_browser:
        threading.Thread(target=show, args=(args.port, address), daemon=True).start()  # it asks this server, which starts below
    try:
        server.serve_forever()
        print(time.strftime("%Y-%m-%d %H:%M:%S"), "Dossier was asked to stop")
    except KeyboardInterrupt:
        pass
    finally:
        app.browser.quit()


if __name__ == "__main__":
    main()
