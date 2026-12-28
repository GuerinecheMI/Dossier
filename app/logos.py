"""Company logos, kept on this computer. They come only from the address a job feed gave, or from the
company's careers page on the job site itself. Every download is untrusted."""
import hashlib
import html
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from .boards import read_board
from .db import now
from .reader import AGENT

MAX_BYTES, SECONDS, HOPS = 1_500_000, 10, 4
SMALLEST, LARGEST, WIDEST = 24, 4096, 6
WAIT_DAYS = 14
GAPS = {"page": 1.0, "image": 0.25}  # seconds between two requests to the same site
ENDINGS = {"inc", "ltd", "llc", "gmbh", "limited", "corp"}
MIMES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
NAME = re.compile(r"[0-9a-f]{20}\.(png|jpg|gif|webp)")
SERVICES = re.compile(r"(?:^|\.)(?:clearbit\.com|logo\.dev|brandfetch\.(?:io|com)|icon\.horse|faviconkit\.com|uplead\.com|"
                      r"(?:s2|t\d)\.gstatic\.com|google\.com|duckduckgo\.com|unavatar\.io)$")
SCHEMA = """CREATE TABLE IF NOT EXISTS logos (
  company TEXT PRIMARY KEY, url TEXT DEFAULT '', name TEXT DEFAULT '', tried_at TEXT DEFAULT '')"""

# Each job site: the page to read, and where it keeps company images (matched on host and path).
SITES = {
    "greenhouse": ("https://job-boards.greenhouse.io/{}", r"[\w.-]+\.cdn\.greenhouse\.io/"),
    "greenhouse_eu": ("https://job-boards.eu.greenhouse.io/{}", r"[\w.-]+\.cdn\.greenhouse\.io/"),
    "lever": ("https://jobs.lever.co/{}", r"lever-client-logos\.s3[\w.-]*\.amazonaws\.com/"),
    "lever_eu": ("https://jobs.eu.lever.co/{}", r"lever-(?:eu-)?client-logos[\w-]*\.s3[\w.-]*\.amazonaws\.com/"),
    "ashby": ("https://jobs.ashbyhq.com/{}", r"app\.ashbyhq\.com/api/images/"),
    "workable": ("https://apply.workable.com/api/v1/accounts/{}", r"(?:workablehr\.s3[\w.-]*\.amazonaws\.com|s3[\w.-]*\.amazonaws\.com/workablehr|[\w.-]+\.workable\.com)/"),
    "teamtailor": ("https://{}.teamtailor.com/", r"[\w.-]+\.teamtailor-cdn\.com/"),
    "personio": ("https://{}/", r"[\w.-]+\.personio\.(?:de|com)/"),
    "bamboohr": ("https://{}.bamboohr.com/careers", r"[\w.-]+\.bamboohr\.com/"),
    "breezy": ("https://{}.breezy.hr/", r"[\w.-]+\.breezy\.hr/"),
    "pinpoint": ("https://{}.pinpointhq.com/", r"[\w.-]+\.pinpointhq\.com/"),
    "rippling": ("https://ats.rippling.com/{}/jobs", r"[\w.-]+\.rippling\.com/"),
    "homerun": ("https://{}.homerun.co/", r"[\w.-]+\.homerun\.co/"),
}
GENERIC = re.compile(r"favicon|powered|placeholder|default|/(?:assets|static|packs|_next|build)/|/(?:greenhouse|lever|ashby|workable|teamtailor|"
                     r"personio|bamboohr|breezy|pinpoint|rippling|homerun)[\w-]*logo", re.I)


def board_of(url):
    """boards.read_board, with Greenhouse's European site told apart: it has its own pages."""
    found = read_board(url)
    return ("greenhouse_eu", found[1]) if found and found[0] == "greenhouse" and ".eu.greenhouse.io" in urlsplit(url).netloc.lower() else found


class Refused(ValueError):
    """An address or a file that isn't accepted."""


class OutOfTime(Exception):
    """The whole run is over. Says nothing about the logo."""


def company_key(name):
    """One key per company, however its legal ending is written."""
    words = str(name or "").lower().split()
    kept = list(words)
    while len(kept) > 1 and kept[-1].strip(".,") in ENDINGS:
        kept.pop()
    return " ".join(kept).rstrip(" ,") or " ".join(words)


# ---------- images ----------

def _jpeg_size(data):
    at = 2
    while at + 9 <= len(data) and data[at] == 0xFF:
        mark = data[at + 1]
        if mark == 0xFF:  # padding
            at += 1
        elif mark == 0x01 or 0xD0 <= mark <= 0xD7:
            at += 2
        elif 0xC0 <= mark <= 0xCF and mark not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
        else:
            at += 2 + max(2, int.from_bytes(data[at + 2:at + 4], "big"))
    return 0, 0


def _webp_size(data):
    kind = data[12:16]
    if kind == b"VP8X":
        return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    if kind == b"VP8L" and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return 1 + (bits & 0x3FFF), 1 + (bits >> 14 & 0x3FFF)
    if kind == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
    return 0, 0


def measure(data):
    """(extension, width, height) read from the bytes alone. Refuses anything else."""
    ext, size = "", (0, 0)
    if len(data) >= 30:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
            ext, size = "png", (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))
        elif data[:3] == b"\xff\xd8\xff":
            ext, size = "jpg", _jpeg_size(data)
        elif data[:6] in (b"GIF87a", b"GIF89a"):
            ext, size = "gif", (int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little"))
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            ext, size = "webp", _webp_size(data)
    if not ext:
        raise Refused("Not a PNG, JPEG, GIF or WebP image")
    if min(size) < SMALLEST or max(size) > LARGEST or max(size) > WIDEST * min(size):
        raise Refused(f"Unusable size {size[0]} x {size[1]}")
    return (ext, *size)


SAVE_EVERY = 3  # seconds
TRUST = ssl.create_default_context()  # reading the computer's certificates again for every logo is slow

# ---------- downloads ----------

def is_public(address):
    """False for private, loopback, link-local and other special addresses, also when wrapped in IPv6."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo or (None, None))[1]
        if ip in ipaddress.ip_network("64:ff9b::/96"):
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inner:
            return is_public(str(inner))
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def check_url(url):
    """The host and path of an address that may be asked. Refuses all others."""
    try:
        u = urlsplit(url)
        port = u.port
        host = (u.hostname or "").rstrip(".").encode("idna").decode()
    except ValueError:
        raise Refused("Unreadable address")
    if u.scheme != "https" or not host or port not in (None, 443) or u.username is not None or u.password is not None:
        raise Refused("Only plain https addresses are read")
    if SERVICES.search(host):
        raise Refused("Logo services are never asked")
    safe = "/%:=&?~+!$,;'@()*"
    return host, (quote(u.path, safe) or "/") + ("?" + quote(u.query, safe) if u.query else "")


def _connect(host, seconds):
    """Connects to the very address that was checked, so a second lookup can't swap it."""
    found = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)))
    if not found or not all(is_public(a) for a in found):
        raise Refused("Not a public address")
    end, problem = time.monotonic() + seconds, None
    for address in found[:4]:
        try:
            raw = socket.create_connection((address, 443), timeout=max(0.1, min(4, end - time.monotonic())))
        except OSError as e:
            problem = e
            continue
        try:
            return TRUST.wrap_socket(raw, server_hostname=host, do_handshake_on_connect=False)
        except BaseException:
            raw.close()
            raise
    raise problem


def _stop(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _ask(url, end):
    """One request. Returns (status, where it points, bytes). `end` is a hard limit, however slowly a site drips."""
    host, path = check_url(url)
    left = end - time.monotonic()
    if left <= 0:
        raise TimeoutError("Too slow")
    sock = _connect(host, left)
    left = max(0.1, end - time.monotonic())
    timer = threading.Timer(left, _stop, (sock,))
    timer.daemon = True
    timer.start()
    try:
        sock.settimeout(left)
        if isinstance(sock, ssl.SSLSocket):
            sock.do_handshake()
        con = http.client.HTTPSConnection(host)
        con.sock, con.auto_open = sock, 0
        con.request("GET", path, headers={"User-Agent": AGENT, "Accept": "image/png,image/webp,image/jpeg,image/gif,text/html,application/json",
                                          "Accept-Encoding": "identity", "Connection": "close"})
        with con.getresponse() as r:
            if r.status != 200:
                return r.status, r.headers.get("Location", ""), b""
            if (r.length or 0) > MAX_BYTES:
                raise Refused("Too large")
            data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise Refused("Too large")
            if r.length or time.monotonic() >= end:
                raise TimeoutError("Cut short")
            return 200, "", data
    finally:
        timer.cancel()
        sock.close()


def download(url, allowed=None, seconds=SECONDS):
    """(final address, bytes). Every redirect is checked like the first address, and by `allowed` when given."""
    end = time.monotonic() + seconds
    for hop in range(HOPS):
        if allowed and not allowed(url):
            raise Refused("Leaves the job site")
        status, to, data = _ask(url, end)
        if status == 200:
            return url, data
        if status not in (301, 302, 303, 307, 308) or not to:
            raise Refused(f"Answered {status}")
        url = urljoin(url, to)
    raise Refused("Too many redirects")


# ---------- careers pages ----------

def on_site(url, kind=None):
    """True for an image kept by a job site (by that one, when `kind` is given)."""
    u = urlsplit(url)
    return any(re.match(SITES[k][1], (u.hostname or "") + u.path, re.I) for k in ([kind] if kind else SITES))


TAG = re.compile(r"<([a-zA-Z][\w-]*)\b([^<>]{0,4000})>")
ATTR = re.compile(r"""([\w:-]{1,60})\s*=\s*(?:"([^"]*)"|'([^']*)')""")
IN_JSON = re.compile(r'"(\w{0,40}logo\w{0,40})"\s*:\s*(?:\{[^{}]{0,400}?"(?:url|src)"\s*:\s*)?"((?:https:)?//[^"\s]{4,2000})"', re.I)


def find_logos(page, base, kind):
    """Logo addresses on a careers page, best first: named square, then logos, then the sharing image."""
    found, before = [], ""
    plain = page.replace('\\"', '"').replace("\\/", "/").replace("\\u002F", "/").replace("\\u0026", "&")
    for key, url in IN_JSON.findall(plain):
        found.append((0 if re.search("square|icon", key, re.I) else 1, url))
    for tag, rest in TAG.findall(page):
        a = {k.lower(): html.unescape(x or y) for k, x, y in ATTR.findall(rest)}
        tag = tag.lower()
        if tag == "meta" and (a.get("property") or a.get("name")) in ("og:image", "og:image:secure_url", "twitter:image"):
            found.append((2, a.get("content", "")))
        elif tag == "img" and "logo" in " ".join([before, *(a.get(k, "") for k in ("class", "id", "alt", "src"))]).lower():
            found.append((1, a.get("src", "")))
        before = a.get("class", "") + " " + a.get("id", "")
    out = {}
    for rank, url in sorted(found, key=lambda f: f[0]):
        try:
            url = urljoin(base, url.strip())
            if url.startswith("https://") and on_site(url, kind) and not GENERIC.search(urlsplit(url).path):
                out.setdefault(url, rank)
        except ValueError:
            continue
    return list(out.items())


class Logos:
    def __init__(self, store):
        self.store, self.folder = store, store.folder / "logos"
        self.running, self.turns, self.guard, self.round = threading.Lock(), {}, threading.Lock(), 0
        with store.lock:
            store.con.create_function("company_key", 1, company_key, deterministic=True)
        store.run(SCHEMA)

    def note(self, jobs):
        """Remembers the logo address each feed gave. A working logo stays, a failed one keeps its wait."""
        given = {}
        for j in jobs:
            url, key = str(j.get("logo") or ""), company_key(j.get("company"))
            if key and url.startswith("https://") and len(url) <= 2000:
                given.setdefault(key, url)
        if not given:
            return
        with self.store.lock, self.store.con:
            self.store.con.executemany(
                "INSERT INTO logos (company,url) VALUES (?,?) ON CONFLICT(company) DO UPDATE SET url=excluded.url, tried_at='' "
                "WHERE name='' AND url<>excluded.url AND (url='' OR tried_at<?)", [(k, u, self._cut()) for k, u in given.items()])

    def file(self, name):
        """(bytes, mime) of a stored logo, or None."""
        m = NAME.fullmatch(name) if isinstance(name, str) else None
        try:
            return ((self.folder / name).read_bytes(), MIMES[m.group(1)]) if m else None
        except OSError:
            return None

    def clear(self):
        """Forgets every logo. A run still going on can't bring one back."""
        with self.store.lock:
            self.round += 1
            self.store.run("DELETE FROM logos")
            for f in self.folder.glob("*"):
                if NAME.fullmatch(f.name.removesuffix(".part")):
                    f.unlink(missing_ok=True)

    def fill(self, seconds=90, workers=4):
        """Downloads missing logos, unhurried. Returns how many companies got one. Never raises."""
        if not self.running.acquire(blocking=False):
            return 0
        try:
            return self._fill(time.monotonic() + seconds, workers)
        except Exception:
            return 0
        finally:
            self.running.release()

    # ----- inside a run -----
    @staticmethod
    def _cut():
        return (datetime.now(timezone.utc) - timedelta(days=WAIT_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _plan(self):
        """{what to read: companies}. Best matching jobs first, then spread so one site doesn't hold up the others."""
        cut, files = self._cut(), {f.name for f in self.folder.glob("*")}
        rows = {r["company"]: r for r in self.store.rows("SELECT * FROM logos")}
        jobs = self.store.rows("SELECT company_key(company) k, url FROM jobs WHERE company<>'' ORDER BY blocked, score DESC")
        links, tasks = dict.fromkeys(j["k"] for j in jobs), {}
        for j in jobs:
            row = rows.get(j["k"])
            if not links[j["k"]] and (not row or not row["url"] and row["tried_at"] < cut):
                links[j["k"]] = board_of(j["url"])
        for key in [*links, *(k for k in rows if k not in links)]:
            row = rows.get(key) or {"url": "", "name": "", "tried_at": ""}
            if row["url"] and (row["name"] not in files if row["name"] else row["tried_at"] < cut):
                tasks.setdefault(row["url"], []).append(key)
            elif links.get(key):
                tasks.setdefault(links[key], []).append(key)
        seen = {}

        def turn(task):
            site = task[0] if isinstance(task, tuple) else urlsplit(task).netloc
            seen[site] = seen.get(site, 0) + 1
            return seen[site]
        return [(t, tasks[t]) for t in sorted(tasks, key=turn)]

    def _fill(self, end, workers):
        with self.store.lock:
            todo, round_ = self._plan(), self.round
        todo.reverse()
        got, failed, answered, done = [], [], [], []

        def work():
            while time.monotonic() < end:
                try:
                    task, companies = todo.pop()
                except IndexError:
                    return
                try:
                    url, data, ext = self._page(*task, end) if isinstance(task, tuple) else self._image(task, end)
                    done.append((companies, url, self._keep(data, ext)))
                    got.extend(companies)
                    answered.append(1)
                except OutOfTime:
                    return
                except Exception as e:
                    if time.monotonic() < end:  # cut off by the end of the run is not a failure
                        failed.append(("" if isinstance(task, tuple) else task, companies))
                        if not isinstance(e, socket.gaierror):
                            answered.append(1)
        threads = [threading.Thread(target=work, daemon=True) for _ in range(max(1, min(workers, len(todo))))]
        for t in threads:
            t.start()
        for t in threads:
            while t.is_alive() and time.monotonic() < end + 1:
                t.join(SAVE_EVERY)
                self._save(done, round_)
        self._save(done, round_)
        if answered:  # no name found for any site means this computer is offline: try again next time
            with self.store.lock, self.store.con:
                if round_ == self.round:
                    self.store.con.executemany(
                        "INSERT INTO logos (company,url,tried_at) VALUES (?,?,?) ON CONFLICT(company) DO UPDATE SET name='', tried_at=excluded.tried_at "
                        "WHERE url=excluded.url", [(c, url, now()) for url, companies in list(failed) for c in companies])
        return len(got)

    def _read(self, url, end, pace, allowed=None):
        """Downloads in turn: one request at a time for each site, with a pause between."""
        with self.guard:
            turn = self.turns.setdefault(urlsplit(url).netloc.lower(), {"lock": threading.Lock(), "next": 0.0})
        if not turn["lock"].acquire(timeout=max(0, end - time.monotonic())):
            raise OutOfTime
        try:
            wait = max(0, turn["next"] - time.monotonic())
            left = end - time.monotonic() - wait
            if left <= 0:
                raise OutOfTime
            time.sleep(wait)
            try:
                return download(url, allowed, min(SECONDS, left))
            finally:
                turn["next"] = time.monotonic() + GAPS[pace]
        finally:
            turn["lock"].release()

    def _image(self, url, end, kind=None):
        """An image a job site keeps must also be answered by that site."""
        data = self._read(url, end, "image", (lambda u: on_site(u, kind)) if kind or on_site(url) else None)[1]
        return url, data, measure(data)[0]

    def _page(self, kind, slug, end):
        """Reads one careers page and takes its best logo: a square one if there is, else the first kind found."""
        page = SITES[kind][0].format(quote(slug, safe=""))
        if kind == "pinpoint":  # as in boards.fetch_pinpoint: some of these ask not to be read
            self._ask_first(page, end)

        def same(url):
            return url == page or tuple(x.lower() for x in board_of(url) or ()) == (kind, slug.lower())
        base, raw = self._read(page, end, "page", same)
        best, problem = None, Refused("No logo on the page")
        for url, rank in find_logos(raw.decode("utf-8", "replace"), base, kind)[:3]:
            try:
                got = self._image(url, end, kind)
            except OutOfTime:
                raise
            except Exception as e:
                problem = e
                continue
            _, w, h = measure(got[1])
            ratio = max(w, h) / min(w, h)
            if ratio <= 1.3:
                return got
            if not best or (rank == 2, ratio) < best[0]:
                best = (rank == 2, ratio), got
        if not best:
            raise problem
        return best[1]

    def _ask_first(self, page, end):
        robots = RobotFileParser()
        try:
            robots.parse(self._read(page + "robots.txt", end, "page", lambda u: u == page + "robots.txt")[1].decode("utf-8", "replace").splitlines())
        except Refused as e:
            if "404" not in str(e):
                raise
            robots.parse([])
        if not robots.can_fetch(AGENT, page):
            raise Refused("This careers site asks not to be read by programs")

    def _keep(self, data, ext):
        """Writes the file, outside the lock because a disk can be slow. Returns its name."""
        name = f"{hashlib.sha256(data).hexdigest()[:20]}.{ext}"
        self.folder.mkdir(parents=True, exist_ok=True)
        if not (self.folder / name).exists():
            part = self.folder / f"{name}.{threading.get_ident()}.part"
            part.write_bytes(data)
            part.replace(self.folder / name)
        return name

    def _save(self, done, round_):
        """Records a batch of logos in one go. One commit each would hold up the whole app on a slow disk."""
        batch = [done.pop() for _ in range(len(done))]
        if not batch:
            return
        with self.store.lock:
            if round_ != self.round:  # everything was deleted meanwhile
                for _, _, name in batch:
                    (self.folder / name).unlink(missing_ok=True)
                return
            with self.store.con:
                self.store.con.executemany(
                    "INSERT INTO logos VALUES (?,?,?,?) ON CONFLICT(company) DO UPDATE SET url=excluded.url, name=excluded.name, tried_at=excluded.tried_at",
                    [(c, url, name, now()) for companies, url, name in batch for c in companies])
