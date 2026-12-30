"""What a new user meets: suggestions from their profile, the PDF they save from LinkedIn, and an empty practice copy of Dossier."""
import base64
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from pathlib import Path

from . import complete, suggest
from .applyqueue import Refused

WATCH_FOR = 15 * 60  # seconds
IDLE = 2 * 3600
PREFIX = "dossier-practice-"


# ---------- where this computer is ----------

def here():
    """The two-letter country this computer is set to, such as "PT", or "". Offered as a guess, and never sent anywhere."""
    try:
        if os.name == "nt":
            import ctypes
            name = ctypes.create_unicode_buffer(16)
            ctypes.windll.kernel32.GetUserDefaultGeoName(name, 16)
            code = name.value
        else:
            code = (re.search(r"_([A-Z]{2})\b", os.environ.get("LC_ALL") or os.environ.get("LANG") or "") or ("", ""))[1]
        return code if re.fullmatch(r"[A-Z]{2}", code) else ""
    except Exception:  # an old Windows, or no such setting
        return ""


# ---------- the PDF from LinkedIn ----------

def downloads():
    """The folder that browsers save to."""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as key:
                return Path(winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
        except OSError:
            pass
    try:
        m = re.search(r'^XDG_DOWNLOAD_DIR="\$HOME/([^"]+)"', (Path.home() / ".config" / "user-dirs.dirs").read_text(encoding="utf-8"), re.M)
        if m:
            return Path.home() / m[1]
    except OSError:
        pass
    return Path.home() / "Downloads"


class Watch:
    """Waits for the PDF someone is about to save. It looks only after they ask, only at PDFs that weren't there before, and for 15 minutes at most."""

    def __init__(self):
        self.since, self.folder, self.known = 0, None, set()

    def _pdfs(self):
        found = {}
        for entry in os.scandir(self.folder):
            if entry.name.lower().endswith(".pdf") and entry.is_file():
                info = entry.stat()
                found[entry.name, info.st_mtime_ns, info.st_size] = Path(entry.path)
        return found

    def start(self):
        self.folder = downloads()
        try:
            self.known, self.since = set(self._pdfs()), time.time()
        except OSError:
            self.since = 0
        return bool(self.since)

    def stop(self):
        self.since = 0

    def look(self):
        """The new PDF, once, or None. One that is still being saved comes later."""
        if not self.since or time.time() - self.since > WATCH_FOR:
            return None
        try:
            fresh = {k: f for k, f in self._pdfs().items() if k not in self.known}
            for key in sorted(fresh, key=lambda k: k[1], reverse=True):
                if not 500 < key[2] < 15_000_000:
                    continue
                data = fresh[key].read_bytes()
                if b"%PDF-" in data[:1024] and b"%%EOF" in data[-1024:]:
                    self.known.add(key)
                    return {"name": key[0], "data": base64.b64encode(data).decode()}
        except OSError:  # the browser is still busy with it
            pass
        return None


# ---------- the practice copy ----------

def practise(app):
    """Opens a second, empty Dossier with its own address and its own temporary folder. It knows nothing of this one."""
    from .db import Store
    from .server import make_server
    if app.practice:
        raise Refused("This is the practice copy already", 400)
    close(app)
    server = make_server(Store(tempfile.mkdtemp(prefix=PREFIX)), 0)
    server.app.practice = secrets.token_hex(6)
    app.trial = server

    def run():
        server.serve_forever()
        server.server_close()
        _delete(server.app)

    def look_after():
        while app.trial is server:
            time.sleep(60)
            if forgotten(server.app):
                close(app)
    threading.Thread(target=run, daemon=True).start()
    threading.Thread(target=look_after, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/#/welcome"


def forgotten(trial):
    return time.time() - trial.asked > IDLE


def close(app):
    server, app.trial = app.trial, None
    if server:
        server.shutdown()


def _delete(app):
    """Removes the practice data as soon as nothing in it is being written any more."""
    folder = app.store.folder
    for _ in range(300):
        if not app.fetching["running"] and app.rescoring is None and not getattr(app, "rehearsing", False):
            break
        time.sleep(1)
    try:
        with app.store.lock:
            app.store.con.close()
    finally:
        for _ in range(20):  # the logos may still be on their way
            shutil.rmtree(folder, ignore_errors=True)
            if not folder.exists():
                return
            time.sleep(0.5)


def sweep(parent=None, older_than=86400):
    """Removes practice folders that a crash or a shutdown left behind. One that is in use has an open database, and stays."""
    try:
        for f in Path(parent or tempfile.gettempdir()).glob(PREFIX + "*"):
            db = f / "dossier.db"
            if time.time() - max((x.stat().st_mtime for x in (f, db) if x.exists()), default=0) < max(older_than, 60):
                continue
            shutil.rmtree(f, ignore_errors=True)
    except OSError:
        pass


# ---------- routes ----------

def api(app, method, path, body):
    if (method, path) == ("GET", "/api/suggest"):
        return {**suggest.wishes(app.profile), "here": here()}
    if (method, path) == ("GET", "/api/about"):
        return complete.about(app.profile)
    if path == "/api/setup/watch":
        if method == "POST":
            return {"watching": False if app.watch.stop() or body.get("stop") else app.watch.start()}
        if method == "GET":
            return {"file": app.watch.look()}
    if (method, path) == ("POST", "/api/practice"):
        return {"url": practise(app)}
    return None
