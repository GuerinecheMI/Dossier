"""Runs Dossier's program inside the browser extension. The program itself (app/) is the same as on a computer.

Three things work differently in a browser, and are replaced here before the program is loaded:
- There are no threads. Every thread is a task that gives way to the others whenever it waits (JavaScript Promise Integration).
- There are no sockets. Addresses are read with the browser's own fetch, without cookies.
- There is no web server. A request comes in as a message, and goes through the same handler as on a computer.
"""
import io
import json
import sys
import threading
import time
import types
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path

from js import dossier as js
from pyodide.ffi import create_proxy, run_sync, to_js

# ---------- threads ----------


class Task:
    """Who is running: a thread of the program, or one request."""
    count = 0

    def __init__(self, name="", daemon=True, polite=False):
        Task.count += 1
        self.ident = self.native_id = Task.count
        self.name, self.daemon, self.polite = name or f"Task-{self.ident}", daemon, polite
        self.resting = False  # in a long sleep, so not at work

    def is_alive(self):
        return True


main = Task("MainThread")
state = types.SimpleNamespace(now=main, since=time.monotonic())
working = set()


def wait(promise):
    """The one place where a task stops for something. The others run meanwhile."""
    me = state.now
    try:
        return run_sync(promise)
    finally:
        state.now, state.since = me, time.monotonic()


def sleep(seconds):
    me = state.now
    me.resting = seconds >= 30
    try:
        wait(js.nap(max(0, seconds) * 1000))
    finally:
        me.resting = False


def breathe():
    """Long work in the background lets the page be answered now and then."""
    if state.now.polite and time.monotonic() - state.since > 0.03:
        wait(js.nap(0))


class Lock:
    def __init__(self):
        self.held, self.line = False, []

    def _take(self, blocking, timeout, free):
        end = None if timeout is None or timeout < 0 else time.monotonic() + timeout
        while not free():
            left = -1 if end is None else (end - time.monotonic()) * 1000
            if not blocking or (end is not None and left <= 0):
                return False
            gate = js.gate()
            self.line.append(gate)
            if not wait(gate.wait(left)):
                if gate in self.line:
                    self.line.remove(gate)
                else:  # its turn came at the very moment it gave up, so the next one gets it
                    self._next()
        return True

    def _next(self):
        if self.line:
            self.line.pop(0).open()

    def acquire(self, blocking=True, timeout=-1):
        if not self._take(blocking, timeout, lambda: not self.held):
            return False
        self.held = True
        return True

    def release(self):
        if not self.held:
            raise RuntimeError("release unlocked lock")
        self.held = False
        self._next()

    def locked(self):
        return self.held

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *a):
        self.release()


class RLock(Lock):
    def __init__(self):
        super().__init__()
        self.owner, self.depth = None, 0

    def acquire(self, blocking=True, timeout=-1):
        if not self._take(blocking, timeout, lambda: self.owner in (None, state.now)):
            return False
        self.owner, self.depth = state.now, self.depth + 1
        return True

    def release(self):
        if self.owner is not state.now:
            raise RuntimeError("cannot release un-acquired lock")
        self.depth -= 1
        if not self.depth:
            self.owner = None
            self._next()
            breathe()

    def locked(self):
        return self.owner is not None

    # what threading.Condition asks of a lock
    def _is_owned(self):
        return self.owner is state.now

    def _release_save(self):
        depth, self.depth, self.owner = self.depth, 0, None
        self._next()
        return depth

    def _acquire_restore(self, depth):
        self._take(True, -1, lambda: self.owner is None)
        self.owner, self.depth = state.now, depth


class Thread(Task):
    def __init__(self, group=None, target=None, name=None, args=(), kwargs=None, *, daemon=None):
        super().__init__(name or "", bool(daemon), polite=True)
        self.target, self.args, self.kwargs, self.begun, self.over = target, args, kwargs or {}, False, threading.Event()

    def run(self):
        if self.target:
            self.target(*self.args, **self.kwargs)

    def _work(self):
        state.now, state.since = self, time.monotonic()
        try:
            self.run()
        except BaseException as e:
            print(f"{self.name} stopped: {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            working.discard(self)
            self.over.set()

    def start(self):
        if self.begun:
            raise RuntimeError("threads can only be started once")
        self.begun = True
        working.add(self)
        js.start(create_proxy(self._work))

    def is_alive(self):
        return self.begun and not self.over.is_set()

    def join(self, timeout=None):
        self.over.wait(timeout)


class Timer(Thread):
    def __init__(self, interval, function, args=None, kwargs=None):
        super().__init__(target=function, args=args or (), kwargs=kwargs)
        self.interval, self.finished = interval, threading.Event()

    def cancel(self):
        self.finished.set()

    def run(self):
        if not self.finished.wait(self.interval):
            super().run()


threading.Lock = threading._allocate_lock = Lock
threading.RLock = RLock
threading.Thread, threading.Timer = Thread, Timer
threading.current_thread, threading.get_ident = lambda: state.now, lambda: state.now.ident
time.sleep = sleep

# ---------- addresses ----------


class Page(io.BytesIO):
    """An answer, as urllib gives it."""
    def __init__(self, url, status, headers, data):
        super().__init__(data)
        self.url, self.status, self.code, self.headers, self.length = url, status, status, headers, len(data)

    def geturl(self):
        return self.url

    def info(self):
        return self.headers


def ask(url, method="GET", headers=None, data=None, seconds=30, redirect="follow", most=0):
    # The browser names itself, so the program's own User-Agent stays out.
    headers = {k: v for k, v in (headers or {}).items() if k.lower() not in ("user-agent", "host", "content-length", "accept-encoding")}
    if url.startswith("https://api.anthropic.com/"):
        headers["anthropic-dangerous-direct-browser-access"] = "true"  # their word for: the key is the user's own, and in the user's browser
    got = wait(js.read(url, json.dumps({"method": method, "headers": headers, "seconds": seconds, "redirect": redirect, "most": most}), to_js(data) if data else None))
    problem = getattr(got, "error", None)
    if problem:
        raise urllib.error.URLError("Took too long" if "Timeout" in problem else "No answer, or this browser wasn't allowed to read it")
    info = Message()
    for k, v in json.loads(got.headers).items():
        info[k] = v
    return Page(got.url, got.status, info, got.body.to_bytes())


def open_url(self, fullurl, data=None, timeout=30):
    """OpenerDirector.open. The browser follows redirects itself, so where it ended up is checked afterwards. What carries data, and
    maybe a key, is never sent on."""
    req = fullurl if isinstance(fullurl, urllib.request.Request) else urllib.request.Request(fullurl, data)
    method = req.get_method()
    page = ask(req.full_url, method, dict(req.header_items()), req.data, timeout if isinstance(timeout, (int, float)) else 30, "follow" if method == "GET" else "manual")
    if page.status >= 400 or page.status == 302:
        raise urllib.error.HTTPError(page.url, page.status, f"Answered {page.status}", page.headers, page)
    if page.url.split("#")[0] != req.full_url.split("#")[0]:
        for h in self.handlers:
            if isinstance(h, urllib.request.HTTPRedirectHandler) and h.redirect_request(req, page, 302, "Found", page.headers, page.url) is None:
                raise urllib.error.HTTPError(page.url, 302, "Moved", page.headers, page)
    return page


urllib.request.OpenerDirector.open = open_url
import socket  # noqa: E402


def lookup(host, port=0, *a, **k):
    """The browser does the looking up. This only tells names on the open web from names of computers nearby."""
    if "." not in host or host.lower().rstrip(".").endswith((".local", ".localhost", ".internal", ".lan", ".home", ".home.arpa")):
        raise socket.gaierror("No such public name")
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port))]


socket.getaddrinfo = lookup

# ---------- the program ----------

import sqlite3  # noqa: E402

HOME, DISK = Path("/data"), Path("/disk/dossier.db")
_connect = sqlite3.connect


def connect(path, *a, **k):
    if Path(path) != HOME / "dossier.db":
        return _connect(path, *a, **k)
    con = _connect(DISK, *a, **k)
    con.execute("PRAGMA journal_mode=TRUNCATE")  # the folder it's in has exactly two files, so the journal is emptied and not deleted
    con.execute("CREATE TABLE IF NOT EXISTS files (name TEXT PRIMARY KEY, data BLOB NOT NULL)")
    return con


sqlite3.connect = connect

from app import reader  # noqa: E402

_job = reader.job


def job(*a, **k):
    breathe()
    return _job(*a, **k)


reader.job = job

from app import apply, applyqueue, logos, newcomer, replies, server  # noqa: E402
from app.db import RESUME_FILE, Store  # noqa: E402


def download(url, allowed=None, seconds=logos.SECONDS):
    """logos.download without sockets."""
    logos.check_url(url)
    if allowed and not allowed(url):
        raise logos.Refused("Leaves the job site")
    page = ask(url, headers={"Accept": "image/png,image/webp,image/jpeg,image/gif,text/html,application/json"}, seconds=max(0.1, seconds), most=logos.MAX_BYTES)
    logos.check_url(page.url)
    if allowed and not allowed(page.url):
        raise logos.Refused("Leaves the job site")
    if page.status != 200:
        raise logos.Refused(f"Answered {page.status}")
    if page.length > logos.MAX_BYTES:
        raise logos.Refused("Too large")
    return page.url, page.read()


logos.download = download
app = trial = None


class Files:
    """The few files next to the database, such as an uploaded resume and the logos, are kept inside it."""
    def __init__(self, store):
        self.store, self.known = store, {}
        for r in store.rows("SELECT name, data FROM files"):
            at = HOME / r["name"]
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_bytes(r["data"])
        self.known = self.look()

    @staticmethod
    def look():
        found = [HOME / RESUME_FILE, *(f for f in (HOME / "logos").glob("*") if f.suffix != ".part")]
        return {str(f.relative_to(HOME)): (f.stat().st_mtime_ns, f.stat().st_size) for f in found if f.is_file()}

    def keep(self):
        now = self.look()
        if now == self.known:
            return
        with self.store.together():
            for name in self.known.keys() - now.keys():
                self.store.run("DELETE FROM files WHERE name=?", (name,))
            for name in now:
                if now[name] != self.known.get(name):
                    self.store.run("INSERT INTO files VALUES (?,?) ON CONFLICT(name) DO UPDATE SET data=excluded.data", (name, (HOME / name).read_bytes()))
        self.known = now


def practise(owner):
    """The practice copy: a second, empty Dossier that lives in memory only. The page that belongs to it has ?practice in its address."""
    global trial
    import secrets
    import tempfile
    if owner.practice:
        raise newcomer.Refused("This is the practice copy already", 400)
    leave()
    trial = server.App(Store(tempfile.mkdtemp(prefix=newcomer.PREFIX)), app.port)
    trial.practice, trial.stop = secrets.token_hex(6), leave
    return "/index.html?practice=1#/welcome"


def leave():
    global trial
    gone, trial = trial, None
    if gone:
        threading.Thread(target=newcomer._delete, args=(gone,), daemon=True).start()


newcomer.practise = practise
applyqueue._extension = lambda app: {"seen_at": "", "ok": True, "others": bool(getattr(app, "apply_others", False))}  # this is the extension
newcomer.Watch.start = lambda self: False  # an extension can't look into the downloads folder, so the page asks for the file
newcomer.sweep = lambda *a, **k: None
replies.possible = lambda: False  # a browser gives an extension no mail connection
_api = server.App.api


def api(self, method, path, query, body):
    """Tells the page that there is no program beside this extension, so that it doesn't speak of one."""
    out = _api(self, method, path, query, body)
    return {**out, "solo": True} if (method, path) == ("GET", "/api/state") else out


server.App.api = api


def start():
    global app, files
    state.now = Task("start")
    app = server.App(Store(HOME), 8765)
    files = Files(app.store)
    app.start_timer()


def answer(method, path, headers, body, practice):
    """(status, headers as JSON, bytes)"""
    state.now = Task("request")
    here = trial if practice else app
    if not here:
        return 410, '{"Content-Type": "application/json"}', to_js(b'{"error": "The practice copy is closed. Open a new one from Settings"}')
    body, asked = body.to_bytes(), {k.lower(): v for k, v in json.loads(headers).items()}
    send = {"Host": f"127.0.0.1:{here.port}", "Content-Length": str(len(body)), "X-Dossier": asked.get("x-dossier", "")}
    if path.startswith("/api/ext/"):  # these only come from the extension itself
        send["X-Dossier-Token"] = here.store.get("token")
    kind = server.make_handler(here)
    handler = kind.__new__(kind)  # the program's own handler, fed from a message in place of a connection
    lines = [f"{method} {path} HTTP/1.1", *(f"{k}: {v}" for k, v in send.items()), "", ""]
    handler.rfile, handler.wfile, handler.client_address = io.BytesIO("\r\n".join(lines).encode("latin-1") + body), io.BytesIO(), ("127.0.0.1", 0)
    handler.handle_one_request()
    raw = handler.wfile.getvalue()
    head, _, data = raw.partition(b"\r\n\r\n")
    first, *lines = head.decode("latin-1").split("\r\n")
    if here is app:
        files.keep()
    return int(first.split()[1]), json.dumps(dict(x.split(": ", 1) for x in lines)), to_js(data)


def plans():
    """What still has to be done, for worker.js: whether to stay awake, and when to wake up again (in seconds)."""
    files.keep()
    now, last = time.time(), app.store.get("last_fetch", "")
    try:
        import calendar
        due = calendar.timegm(time.strptime(last, "%Y-%m-%dT%H:%M:%SZ")) + server.FETCH_EVERY.total_seconds() - now
    except (TypeError, ValueError):
        due = 0
    due = max(0, due) if app.settings["auto"] and app.profile["full_name"] else 86400
    return json.dumps({"busy": any(not t.resting for t in working), "fetching": app.fetching["running"], "due": due, "on": applyqueue.settings(app.store)["on"]})
