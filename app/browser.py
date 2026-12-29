"""The app's own browser: a window of the Chrome or Edge that is already installed, with a profile of its own.

Dossier starts it, puts its form filler (the extension folder) in it, and talks to it through a pipe that no other
program can reach. The pipe only starts, shows and closes things. Forms are read and filled in by extension/, exactly
as in the browser release, so there is one copy of that code. Only dossier.py makes one of these: the tests, the
practice copy and the browser release run without it. The contract is docs/own-browser.md.
"""
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import apply, applyqueue
from .core import Refused

EXTENSION = Path(__file__).resolve().parent.parent / "extension"
PORT_IN_EXTENSION = "127.0.0.1:8765"  # what its files say, replaced by the port this Dossier runs on
FLAGS = ["--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-features=msImplicitSignin", "--hide-crash-restore-bubble"]
LOOK_EVERY = 5  # seconds
CLOSED_PAUSE = 60  # the person closed the window: that long it stays closed
FAILED_PAUSE = 600
EMPTY_PAUSE = 1800  # nothing worth applying to was found, so don't open a window every few seconds to ask again
IDLE_CLOSE = 300  # a window that Dossier opened by itself is closed when it has had nothing to do for that long
TRIES = 3

WINDOWS = [("Chrome", "chrome.exe", r"Google\Chrome\Application"), ("Edge", "msedge.exe", r"Microsoft\Edge\Application"), ("Brave", "brave.exe", r"BraveSoftware\Brave-Browser\Application")]
MAC = [("Chrome", "Google Chrome"), ("Edge", "Microsoft Edge"), ("Brave", "Brave Browser"), ("Chromium", "Chromium")]
LINUX = [("Chrome", "google-chrome"), ("Chrome", "google-chrome-stable"), ("Edge", "microsoft-edge"), ("Edge", "microsoft-edge-stable"),
         ("Brave", "brave-browser"), ("Chromium", "chromium"), ("Chromium", "chromium-browser")]


class Trouble(Exception):
    pass


# ---------- finding it ----------

def _registered(exe):
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            return winreg.QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
        except OSError:
            pass
    return ""


def find():
    """(name, path) of the browser to use, or None. DOSSIER_BROWSER names another one, or "none"."""
    chosen = os.environ.get("DOSSIER_BROWSER")
    if chosen:
        return ("Edge" if "edge" in chosen.lower() else "Chrome", chosen) if Path(chosen).is_file() else None
    if os.name == "nt":
        folders = [os.environ[k] for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData") if os.environ.get(k)]
        for name, exe, place in WINDOWS:
            for path in [_registered(exe)] + [os.path.join(f, place, exe) for f in folders]:
                if path and os.path.isfile(path):
                    return name, path
    elif sys.platform == "darwin":
        for name, app in MAC:
            for folder in ("/Applications", str(Path.home() / "Applications")):
                path = f"{folder}/{app}.app/Contents/MacOS/{app}"
                if os.path.isfile(path):
                    return name, path
    else:
        for name, command in LINUX:
            path = shutil.which(command)
            if path:
                return name, path
    return None


# ---------- the copy of the extension ----------

def stage(folder, port):
    """Puts the extension where the app's browser reads it. This browser is only for applications, so the copy may work on
    any site. Which sites are really opened is still decided by the settings and by the lists in apply.py and background.js."""
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(EXTENSION, folder, dirs_exist_ok=True)
    for file in [*folder.rglob("*.js"), *folder.rglob("*.json")]:
        text = file.read_text(encoding="utf-8")
        if PORT_IN_EXTENSION in text:
            file.write_text(text.replace(PORT_IN_EXTENSION, f"127.0.0.1:{port}"), encoding="utf-8")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    manifest["host_permissions"] = manifest.get("host_permissions", []) + manifest.pop("optional_host_permissions", [])
    manifest["version_name"] = "app"  # the extension's files can tell by this that Dossier itself put them here
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


# ---------- the pipe ----------

# Hands the two ends of the pipe to the browser as files 3 and 4, where it looks for them. In a process of its own,
# because Dossier has threads running and Python can't safely do this between fork and exec.
SHIM = "import os,sys\nr,w=int(sys.argv[1]),int(sys.argv[2])\nos.dup2(r,3)\nos.dup2(w,4)\nos.close(r)\nos.close(w)\nos.execv(sys.argv[3],sys.argv[3:])"


def _spawn(command):
    """(process, file number to write to, file number to read from)"""
    their_in, our_out = os.pipe()
    our_in, their_out = os.pipe()
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    try:
        if os.name == "nt":
            import msvcrt
            handles = [msvcrt.get_osfhandle(their_in), msvcrt.get_osfhandle(their_out)]
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            info = subprocess.STARTUPINFO(lpAttributeList={"handle_list": handles})
            process = subprocess.Popen(command + [f"--remote-debugging-io-pipes={handles[0]},{handles[1]}"], startupinfo=info, **quiet)
        else:
            import fcntl
            ends = [fcntl.fcntl(fd, fcntl.F_DUPFD, 10) for fd in (their_in, their_out)]  # clear of 3 and 4
            try:
                process = subprocess.Popen([sys.executable, "-I", "-S", "-c", SHIM, *map(str, ends), *command], pass_fds=ends, start_new_session=True, **quiet)
            finally:
                for fd in ends:
                    os.close(fd)
    except OSError:
        os.close(our_out)
        os.close(our_in)
        raise
    finally:
        os.close(their_in)
        os.close(their_out)
    return process, our_out, our_in


class Pipe:
    """One running browser."""

    def __init__(self, command):
        self.process, self.out, self.into = _spawn(command)
        self.lock, self.count, self.waiting, self.open = threading.Lock(), 0, {}, True
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        rest = b""
        try:
            while True:
                got = os.read(self.into, 1 << 16)
                if not got:
                    break
                *whole, rest = (rest + got).split(b"\0")
                for raw in whole:
                    message = json.loads(raw)
                    slot = self.waiting.pop(message.get("id"), None)
                    if slot:
                        slot[1] = message
                        slot[0].set()
        except (OSError, ValueError):
            pass
        with self.lock:
            self.open = False
            for fd in (self.into, self.out):
                os.close(fd)
            left, self.waiting = list(self.waiting.values()), {}
        for slot in left:
            slot[0].set()

    def call(self, method, params=None, session=None, limit=20):
        slot = [threading.Event(), None]
        with self.lock:
            if not self.open:
                raise Trouble("The browser was closed")
            self.count += 1
            number = self.count
            self.waiting[number] = slot
            data = {"id": number, "method": method, "params": params or {}, **({"sessionId": session} if session else {})}
            try:
                os.write(self.out, json.dumps(data).encode() + b"\0")
            except OSError:
                raise Trouble("The browser was closed")
        if not slot[0].wait(limit):
            self.waiting.pop(number, None)
            raise Trouble("The browser didn't answer")
        if slot[1] is None:
            raise Trouble("The browser was closed")
        if "error" in slot[1]:
            raise Trouble(slot[1]["error"].get("message") or "The browser refused")
        return slot[1]["result"]

    def targets(self):
        return self.call("Target.getTargets", {"filter": [{}]})["targetInfos"]

    def run(self, target, script):
        """Runs a line of our own in Dossier's own page or in the extension. Never used on a job site."""
        session = self.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        try:
            got = self.call("Runtime.evaluate", {"expression": script, "awaitPromise": True, "returnByValue": True}, session)
            if got.get("exceptionDetails"):
                raise Trouble(got["exceptionDetails"].get("text") or "It failed inside the browser")
            return got["result"].get("value")
        finally:
            try:
                self.call("Target.detachFromTarget", {"sessionId": session})
            except Trouble:
                pass


# ---------- the app's browser ----------

class Own:
    def __init__(self, app, found=None):
        self.app, self.token = app, app.store.get("token_own") or ""
        self.name, self.path = found or find() or ("", "")
        self.folder = app.store.folder / "browser"
        self.lock, self.pipe, self.extension = threading.RLock(), None, ""
        self.error, self.alone, self.stopping = "", False, False
        self.closed_at = self.failed_at = self.busy_at = 0.0
        if not self.token:
            self.token = secrets.token_urlsafe(18)
            app.store.put("token_own", self.token)
        if applyqueue.settings(app.store)["browser"] == "own" and self.usable:
            app.apply_others = True

    @property
    def usable(self):
        return bool(self.path) and not self.error

    @property
    def running(self):
        pipe = self.pipe
        return bool(pipe and pipe.open and pipe.process.poll() is None)

    @property
    def base(self):
        return f"http://127.0.0.1:{self.app.port}/"

    # ----- starting and stopping -----
    def start(self, alone=False):
        """alone: nobody asked for a window, so it starts out of the way."""
        with self.lock:
            if self.running:
                return
            if not self.path:
                raise Trouble("Dossier needs Chrome or Edge on this computer to fill in forms")
            self._gone()
            command = [self.path, f"--user-data-dir={self.folder / 'profile'}", "--remote-debugging-pipe", "--enable-unsafe-extension-debugging", *FLAGS,
                       *(["--start-minimized"] if alone else []), *shlex.split(os.environ.get("DOSSIER_BROWSER_ARGS", "")), "about:blank"]
            try:
                stage(self.folder / "extension", self.app.port)
                self.pipe = Pipe(command)
                self.pipe.call("Browser.getVersion", limit=60)
                self.extension = self.pipe.call("Extensions.loadUnpacked", {"path": str(self.folder / "extension")}, limit=60)["id"]
                self._pair()
                page = self._until(lambda: next((t for t in self.pipe.targets() if t["type"] == "page" and not t["url"].startswith(("chrome-extension:", "devtools:"))), None), "a window")
                if alone:
                    self._window(page["targetId"], "minimized")
                self._go(page["targetId"], self.base)
                self._until(self._home, "Dossier's page")
            except (OSError, Trouble) as e:
                self.error, self.failed_at = f"{self.name} couldn't be started for Dossier: {e}", time.time()
                print(self.error)
                self.stop()
                raise Trouble(self.error)
            self.error, self.alone, self.busy_at = "", alone, time.time()

    def _until(self, check, what, limit=30):
        end = time.time() + limit
        while time.time() < end:
            got = check()
            if got:
                return got
            time.sleep(0.2)
        raise Trouble(f"It never showed {what}")

    def _pair(self):
        keep = json.dumps({"token": self.token, "mode": "app"})

        def tell():
            worker = next((t for t in self.pipe.targets() if t["type"] == "service_worker" and t["url"].startswith(f"chrome-extension://{self.extension}/")), None)
            try:
                return worker and self.pipe.run(worker["targetId"], f"chrome.storage.local.set({keep}).then(() => true)")
            except Trouble:
                if not self.pipe.open:
                    raise
                return False  # it was just starting
        self._until(tell, "the form filler")

    def _go(self, target, url):
        session = self.pipe.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        self.pipe.call("Page.navigate", {"url": url}, session)
        self.pipe.call("Target.detachFromTarget", {"sessionId": session})

    def _window(self, target, state):
        try:
            window = self.pipe.call("Browser.getWindowForTarget", {"targetId": target})
            if state == "minimized" or window["bounds"].get("windowState") == "minimized":
                self.pipe.call("Browser.setWindowBounds", {"windowId": window["windowId"], "bounds": {"windowState": state}})
        except Trouble as e:  # where the window stands is no reason to stop
            print("The window couldn't be moved:", e)

    def stop(self):
        with self.lock:
            pipe, self.pipe = self.pipe, None
            if not pipe:
                return
            try:
                pipe.call("Browser.close", limit=5)
            except Trouble:
                pass
            try:
                pipe.process.wait(10)
            except subprocess.TimeoutExpired:
                pipe.process.kill()
                pipe.process.wait(5)
            self._requeue()

    def _gone(self):
        """The window was closed from outside. A form that was only being filled in goes back in line."""
        if self.pipe and not self.running:
            self.pipe, self.closed_at = None, time.time()
            self._requeue()

    def _requeue(self):
        store = self.app.store
        if applyqueue.settings(store)["browser"] != "own":
            return
        with store.lock:
            for row in store.rows("SELECT job_id, attempts FROM applications WHERE state='filling'"):
                if (row["attempts"] or 0) < TRIES:
                    applyqueue._set(store, row["job_id"], state="queued", run="")
                else:
                    applyqueue._stop(store, row["job_id"], "needs_you", "tab_closed", "The window was closed while the form was being filled in")

    def forget(self):
        """Removes everything this browser remembers: sign-ins, cookies, the downloaded model."""
        with self.lock:
            self.stop()
            for _ in range(20):
                shutil.rmtree(self.folder, ignore_errors=True)
                if not self.folder.exists():
                    return
                time.sleep(0.5)

    def renew(self):
        """After “delete everything”: starts over with an empty browser, and shows it if one was open."""
        with self.lock:
            open_before = self.running and not self.alone
            self.app.store.put("token_own", self.token)
            self.forget()
            try:
                if open_before:
                    self.show()
            except Trouble:
                pass  # said already

    # ----- what is on screen -----
    def _home(self):
        return next((t for t in self.pipe.targets() if t["type"] == "page" and t["url"].startswith(self.base)), None)

    def show(self, path=""):
        """Brings Dossier's own page to the front."""
        with self.lock:
            self.error = ""
            self.start()
            self.alone = False
            home = self._home()
            target = home["targetId"] if home else self.pipe.call("Target.createTarget", {"url": self.base + path})["targetId"]
            if home and path:
                self._go(target, self.base + path)
            self._window(target, "normal")
            self.pipe.call("Target.activateTarget", {"targetId": target})

    def say(self, message, front=True):
        """Passes a message to the extension the way the interface does, through Dossier's own page. Returns what came back."""
        with self.lock:
            self.start()
            if front:
                self.alone = False
            home = self._home()
            target = home["targetId"] if home else self.pipe.call("Target.createTarget", {"url": self.base, "background": True})["targetId"]
            if front:
                self._window(target, "normal")
            script = """(async (message) => {
              const heard = (kind, send, ms) => new Promise((done) => {
                const hear = (e) => { if (e.source === window && e.origin === location.origin && e.data?.dossier === kind) end(e.data); };
                const end = (got) => { removeEventListener("message", hear); clearTimeout(timer); done(got); };
                const timer = setTimeout(() => end(null), ms);
                addEventListener("message", hear);
                postMessage(send, location.origin);
              });
              if (location.origin === "null" || !(await heard("extension", { dossier: "hello" }, 1000))) return false;
              if (message.dossier === "show") return { ok: !!(await heard("shown", message, 3000))?.ok };
              postMessage(message, location.origin);
              return { ok: true };
            })(%s)""" % json.dumps(message)

            def tell():
                try:
                    return self.pipe.run(target, script)
                except Trouble:
                    if not self.pipe.open:
                        raise
                    return False  # the page is still loading
            return self._until(tell, "Dossier's page")["ok"]

    # ----- by itself -----
    def wanted(self):
        """Whether there is something to send without the person."""
        app, store = self.app, self.app.store
        with store.lock:
            config = applyqueue.settings(store)
            if not config["on"] or config["mode"] != "send" or config["browser"] != "own" or applyqueue._sent_today(store) >= config["daily"]:
                return False
            applyqueue._tidy(app)
            if store.rows("SELECT 1 FROM applications WHERE state='queued' LIMIT 1"):
                return True
            ready = store.rows("SELECT * FROM jobs WHERE status='ready' AND id NOT IN (SELECT job_id FROM applications)")
            if any(applyqueue.form_url(app, job) for job in ready):
                return True
            asked, why = getattr(app, "apply_answer", (0, ""))
            if not config["pick"] or (why == "empty" and time.time() - asked < EMPTY_PAUSE):
                return False
            found = store.rows("SELECT DISTINCT company FROM jobs WHERE status IN ('inbox','shortlist') AND blocked=0 AND score>=? AND approved_at IS NULL "
                               "AND id NOT IN (SELECT job_id FROM applications)", (config["min_score"],))
            recent = applyqueue.recent_companies(store, config["wait_days"])
            return any(apply._plain_name(r["company"]) not in recent for r in found)

    def look(self):
        """One round of the watch: opens the browser when there is work, closes one that Dossier opened and no longer needs."""
        with self.lock:
            self._gone()
            now = time.time()
            if not self.running:
                pause = now - self.closed_at < CLOSED_PAUSE or now - self.failed_at < FAILED_PAUSE
                if not self.stopping and self.path and not pause and self.wanted():
                    self.error = ""
                    self.start(alone=True)
                return
            active = self.app.store.rows("SELECT 1 FROM applications WHERE state IN ('filling','submitting')")
            if active or self.wanted():
                self.busy_at = now
            elif self.alone and now - self.busy_at > IDLE_CLOSE:
                pages = [t for t in self.pipe.targets() if t["type"] == "page" and not t["url"].startswith(self.base)]
                if not pages:  # an open form may be waiting for the person
                    self.stop()

    def watch(self):
        def loop():
            while not self.stopping:
                try:
                    self.look()
                except Trouble:
                    pass  # said already
                except Exception as e:
                    print("The app's browser:", e)
                time.sleep(LOOK_EVERY)
        threading.Thread(target=loop, daemon=True).start()

    def quit(self):
        self.stopping = True
        self.stop()

    # ----- routes -----
    def view(self):
        return {"name": self.name, "running": self.running, "error": self.error}

    def api(self, method, path, body):
        try:
            if (method, path) == ("POST", "/api/browser/open"):
                self.show(str(body.get("path") or "")[:200] if str(body.get("path") or "").startswith("#/") else "")
            elif (method, path) == ("POST", "/api/browser/begin"):
                self.say({"dossier": "begin"}, front=applyqueue.settings(self.app.store)["mode"] == "check")
            elif (method, path) == ("POST", "/api/browser/show") and type(body.get("job_id")) is int:
                return {"ok": self.say({"dossier": "show", "job_id": body["job_id"]})}
            else:
                raise Refused("Not found", 404)
        except Trouble as e:
            raise Refused(str(e), 502)
        return self.view()
