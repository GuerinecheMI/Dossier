"""From a job listing to the page with its application form.

A listing on a job board is only an advert. This follows it the way a person would: the Apply link on the listing, or else the
company's own site, its careers page and the job there. Every site's robots.txt is respected, no site is asked for more than a
few pages, and a page that wants an account or a CAPTCHA is left to the person's own browser. Nothing personal is sent.
"""
import html
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote, urljoin, urlsplit

from . import apply, boards, finder, reader
from .db import now

TIMEOUT, MOST_BYTES, PAGES = 12, 4_000_000, 9  # seconds, bytes of one page, pages read for one job
UNLIKELY = re.compile(r"\.(pdf|png|jpe?g|gif|svg|webp|zip|docx?|mp4|css|js|xml)$", re.I)


class Refused(OSError):
    """The site says no: robots.txt, a sign-in wall or a check for robots."""


# ---------- reading pages ----------

def safe(url):
    """An address on the open web that may be read, or None. Listings are untrusted: never a port, an IP address or a computer nearby."""
    url = html.unescape(url or "").strip().replace(" ", "%20")
    if url.startswith("//"):
        url = "https:" + url
    return apply.other_url({"url": re.sub(r"^http:", "https:", url, flags=re.I)})


def _public(host):
    try:
        return all(ipaddress.ip_address(a[4][0].split("%")[0]).is_global for a in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
    except (OSError, ValueError):
        return False


class _Hops(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = safe(newurl)
        if not url or not _public(urlsplit(url).hostname):
            raise Refused("It leads somewhere that isn't read")
        if not may_read(url):
            raise Blocked(url)
        return super().redirect_request(req, fp, code, msg, headers, url)


class Blocked(Refused):
    """A link led to an address that robots.txt keeps programs out of. The address itself is still known."""
    def __init__(self, url):
        super().__init__(url)
        self.url = url


_opener = urllib.request.build_opener(_Hops)
_rules, _locks, _lock = {}, {}, threading.Lock()


def _open(url):
    host = urlsplit(url).hostname
    if not _public(host):
        raise OSError("No such site")
    with _lock:
        turn = _locks.setdefault(host, [threading.Lock(), 0.0])
    with turn[0]:
        time.sleep(max(0, turn[1] - time.monotonic()))
        try:
            req = urllib.request.Request(url, headers={"User-Agent": reader.AGENT, "Accept": "text/html,application/json,*/*", "Accept-Language": "en"})
            with _opener.open(req, timeout=TIMEOUT) as r:
                end, parts, size = time.monotonic() + TIMEOUT, [], 0
                while size < MOST_BYTES and time.monotonic() < end:
                    part = r.read(65536)
                    if not part:
                        break
                    parts.append(part)
                    size += len(part)
                return r.geturl(), b"".join(parts).decode("utf-8", "replace")
        finally:
            turn[1] = time.monotonic() + reader.GAP


def rules_of(text):
    """The rules for every program in a robots.txt, as (allowed, pattern). RFC 9309: * and $ count, unlike in urllib's reader."""
    out, agents, open_group = [], [], False
    for line in text.splitlines():
        name, _, value = line.split("#")[0].partition(":")
        name, value = name.strip().lower(), value.strip()
        if name == "user-agent":
            agents = agents + [value.lower()] if open_group else [value.lower()]
            open_group = True
        elif name in ("allow", "disallow"):
            open_group = False
            if value and any(a == "*" or a == "dossier" for a in agents):
                out.append((name == "allow", value))
    return out


def permits(rules, path):
    best = (0, True)
    for allowed, pattern in rules:
        shape = "".join(".*" if c == "*" else re.escape(c) for c in pattern.removesuffix("$")) + ("$" if pattern.endswith("$") else "")
        if re.match(shape, path) and (len(pattern), allowed) > best:
            best = (len(pattern), allowed)
    return best[1]


def may_read(url):
    u = urlsplit(url)
    if u.hostname not in _rules:
        try:
            _rules[u.hostname] = rules_of(_open(f"https://{u.hostname}/robots.txt")[1]) if u.path != "/robots.txt" else []
        except urllib.error.HTTPError as e:
            _rules[u.hostname] = [] if e.code < 500 else [(False, "/")]
        except (OSError, ValueError):
            _rules[u.hostname] = [(False, "/")]
    return u.path == "/robots.txt" or permits(_rules[u.hostname], (u.path or "/") + (f"?{u.query}" if u.query else ""))


def read(url):
    """(final address, text) of a page."""
    if not may_read(url):
        raise Blocked(url)
    try:
        return _open(url)
    except urllib.error.HTTPError as e:
        raise (Refused if e.code in (401, 403, 429, 503) else OSError)(f"{e.code}") from e


# ---------- what a page says ----------

TAG = re.compile(r"<[^>]+>")
words = lambda s: html.unescape(re.sub(r"\s+", " ", TAG.sub(" ", s))).strip()
APPLY = re.compile(r"^\W*((click )?(here )?to )?(quick |easy )?apply\b.{0,45}$|^\W*(start|begin) (my |your )?application|^\W*(jetzt |online |hier )?bewerben|^\W*postuler\b|"
                   r"^\W*(confirm location (&|and) apply|i'?m interested|submit (your |an )?application|view (the )?(original|job on))", re.I)
CAREERS = re.compile(r"\b(careers?|jobs?|join (us|our team|the team)|work (with|at|for) (us|\w+)|we'?re hiring|open (positions|roles)|vacanc(y|ies)|opportunities|"
                     r"karriere|stellenangebote|recrutement|carri[eè]res?|emplois?|vacatures|empleo)\b", re.I)
SITE = re.compile(r"\b(company )?(web ?site|homepage)\b", re.I)


def links(text, base):
    """[(address, words, whole tag)] of the links on a page."""
    out = []
    for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", text, re.S | re.I):
        href = re.search(r"""\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", m[1], re.I)
        if not href:
            continue
        raw = html.unescape(href[1] or href[2] or href[3] or "").strip()
        try:
            url = safe(urljoin(base, raw))
        except ValueError:
            continue
        if url and not UNLIKELY.search(urlsplit(url).path):
            name = words(m[2]) or words((re.search(r"""(?:aria-label|title)\s*=\s*"([^"]*)""", m[1], re.I) or [0, ""])[1])
            out.append((url, name, m[1]))
    return out


def bare_host(url):
    return re.sub(r"^www\.", "", urlsplit(url).hostname or "")


def _data(text):
    """The JobPosting records in a page."""
    for m in re.finditer(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", text, re.S | re.I):
        try:
            found = json.loads(m[1].strip(), strict=False)
        except ValueError:
            continue
        stack = [found]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack += x
            elif isinstance(x, dict):
                if x.get("@type") == "JobPosting" or (isinstance(x.get("@type"), list) and "JobPosting" in x["@type"]):
                    yield x
                stack += [v for k, v in x.items() if k == "@graph"]


def company_site(text, base):
    """The company's own address, as a job board gives it."""
    here = bare_host(base)
    for post in _data(text):
        org = post.get("hiringOrganization")
        for key in ("sameAs", "url"):
            urls = org.get(key) if isinstance(org, dict) else None
            for u in urls if isinstance(urls, list) else [urls]:
                u = safe(u) if isinstance(u, str) else None
                if u and bare_host(u) != here:
                    return u
    for u, name, tag in links(text, base):
        if bare_host(u) != here and (SITE.search(name) and len(name) < 40 or name.lower() in (bare_host(u), "www." + bare_host(u))):
            return u


NOISE = re.compile(r"\((?:[^)]*\b(?:remote|m/w/d|m/f/d|f/m/d|h/f|f/h|all genders|w/m/d|contract|hybrid|us|usa|uk|eu|emea|full[- ]time|part[- ]time)\b[^)]*)\)|"
                   r"\b(?:remote|m/w/d|f/m/d|m/f/d|h/f|f/h|all genders|full[- ]time|part[- ]time|hybrid)\b", re.I)


def title_key(title):
    """A title without the parts that boards add or drop: “(Remote)”, “(m/w/d)”."""
    return finder.plain(NOISE.sub(" ", html.unescape(title or "")).replace("Sr.", "Senior").replace("Sr ", "Senior ").replace("Jr.", "Junior"))


def titled(title, other):
    """How well two titles agree: 1 the same, 0.8 one is the other with a place or team added, 0 not the same job."""
    a, b = title_key(title), title_key(other)
    if not a or not b:
        return 0
    if a == b:
        return 1
    x, y = sorted((a.split(), b.split()), key=len)
    return 0.8 if len(x) >= 2 and (" ".join(y).startswith(" ".join(x) + " ") or " ".join(y).endswith(" " + " ".join(x))) else 0


def names_job(text, title):
    """Whether a page is about this one job: its heading, its title or its record says so."""
    heads = [words(m[1]) for m in re.finditer(r"<h[1-3]\b[^>]*>(.*?)</h[1-3]>", text, re.S | re.I)][:12]
    top = [words(m[1]) for m in re.finditer(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)][:1]
    top += [html.unescape(m[1]) for m in re.finditer(r"""<meta[^>]+og:title[^>]+content="([^"]*)""", text, re.I)][:1]
    top += [str(p.get("title") or "") for p in _data(text)]
    key = title_key(title)
    return bool(key) and any(titled(title, h) for h in heads + top) or bool(key) and len(key.split()) >= 2 and any(f" {key} " in f" {title_key(t)} " for t in top)


MAIL = re.compile(r"\b(?:apply|send|submit|e-?mail|write|contact)\b[^@.!?]{0,120}?\b(?:to|at|via|through|us|by|:)\W{0,3}(?:e-?mail\W{1,3}(?:to|at)?\W{0,2})?([\w.+-]+@[\w-]+\.[\w.-]*\w)", re.I)
GONE = re.compile(r"no longer (open|accepting|available|active)|(job|position|role|vacancy|posting) (has been |is |was )?(closed|filled|expired|removed)|job not found|page not found|"
                  r"this (job|position) has expired|applications? (are |is )?(now )?closed|nicht mehr verf[uü]gbar", re.I)
# Sites that companies use for their application forms. Whether one asks for an account first is the second value.
FORMS = [(re.compile(p, re.I), account) for p, account in (
    (r"^https://[\w.-]+\.(myworkdayjobs|myworkdaysite)\.com/.*/job/", True), (r"^https://jobs\.smartrecruiters\.com/[^/]+/\d+", False),
    (r"^https://[\w.-]+\.teamtailor\.com/(\w\w(-\w\w)?/)?jobs/\d+", False), (r"^https://[\w-]+\.recruitee\.com/o/", False),
    (r"^https://[\w-]+\.bamboohr\.com/(careers|jobs)/(view\.php\?id=)?\d+", False), (r"^https://[\w-]+\.breezy\.hr/p/", False),
    (r"^https://[\w-]+\.jobs\.personio\.(de|com)/job/", False), (r"^https://[\w-]+\.applytojob\.com/apply/\w+", False),
    (r"^https://jobs\.jobvite\.com/.*/job/", False), (r"^https://[\w.-]+\.icims\.com/jobs/\d+", True), (r"^https://ats\.rippling\.com/.*/jobs/", False),
    (r"^https://[\w-]+\.pinpointhq\.com/.*postings/", False), (r"^https://join\.com/companies/[^/]+/\d+", True), (r"^https://[\w-]+\.homerun\.co/", False),
    (r"^https://[\w.-]+\.(oraclecloud|taleo|successfactors|ultipro|paylocity|adp|dayforcehcm|paycomonline)\.(com|net|eu)/", True),
    (r"^https://(\w+\.)?(typeform|tally|airtable|fillout|jotform|zohorecruit|freshteam|comeet|gem|dover|polymer|wellfound|notion)\.", False))]


def known_form(url):
    """The address Dossier fills without searching, or None."""
    fixed = apply.apply_url({"url": url}, [])
    if fixed:
        return fixed
    number, board = re.search(r"[?&]gh_jid=(\d+)", url), re.search(r"[?&](?:for|board)=([\w-]+)", url)
    return f"https://job-boards.greenhouse.io/embed/job_app?for={board[1]}&token={number[1]}" if number and board else None


BOARD_LINK = re.compile(r"(?:https?:)?(?://|\\/\\/)([\w.-]*(?:greenhouse\.io|lever\.co|ashbyhq\.com|workable\.com|teamtailor\.com|personio\.(?:de|com)|bamboohr\.com|breezy\.hr|pinpointhq\.com|"
                        r"rippling\.com|homerun\.co|recruitee\.com)(?:\\?/[^\s\"'<>\\]*)*(?:\\/[^\s\"'<>\\]*)*)", re.I)


def boards_in(text):
    """Careers pages of kinds that Dossier can read, named anywhere in a page, its scripts included."""
    out = []
    for m in BOARD_LINK.finditer(html.unescape(text)):
        url = "https://" + m[1].replace("\\/", "/")
        slug = re.search(r"greenhouse\.io/embed/job_board(?:/js)?/?\?(?:.*&)?for=([\w-]+)", url)
        if slug:
            url = f"https://job-boards.greenhouse.io/{slug[1]}"
        slug = re.search(r"greenhouse\.io/v1/boards/([\w-]+)|api\.lever\.co/v0/postings/([\w-]+)|api\.ashbyhq\.com/posting-api/job-board/([\w.%-]+)", url)
        if slug:
            url = f"https://job-boards.greenhouse.io/{slug[1]}" if slug[1] else f"https://jobs.lever.co/{slug[2]}" if slug[2] else f"https://jobs.ashbyhq.com/{slug[3]}"
        found = boards.read_board(url)
        if found and found not in [f for f, _ in out] and found[1].lower() not in ("embed", "js", "assets", "cdn", "static", "www", "api", "v0", "v1", "favicon"):
            out.append((found, url))
    return [u for _, u in out][:4]


WORKDAY = re.compile(r"https://([\w-]+\.wd\d+\.myworkdayjobs\.com)/(?:\w\w-\w\w/)?([\w-]+)", re.I)


def in_address(title, urls):
    """The address that spells a job's title, from a site's list of its pages."""
    key, hits = title_key(title).split(), []
    for u in urls if len(key) >= 2 else []:
        for part in unquote(urlsplit(u).path).split("/")[-3:]:
            got = finder.plain(part.replace("_", " ").replace("-", " ")).split()
            if any(got[i:i + len(key)] == key for i in range(min(3, len(got)))) and len(got) <= len(key) + 4:
                hits.append((len(got), u))
                break
    hits.sort()
    return hits[0][1] if hits and (len(hits) == 1 or hits[0][0] < hits[1][0]) else None


# ---------- the trail ----------

_lists, _list_lock = {}, {}


def _board_jobs(url):
    """All jobs on a careers page, read once and shared by the jobs of one company."""
    key = boards.read_board(url)
    with _lock:
        lock = _list_lock.setdefault(key, threading.Lock())
    with lock:
        if key not in _lists:
            kind, slug = key
            try:
                if kind == "greenhouse":
                    raw = reader.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
                    _lists[key] = boards.parse_greenhouse(raw)
                else:
                    _lists[key] = boards.fetch_board(url)
            except Exception:  # a page that can't be read is one that doesn't help
                _lists[key] = None
        return _lists[key]


def _backed(job, text):
    """Whether the text of a job found by its company's name alone shows that it is this one."""
    share = finder.alike(job.get("description"), text)
    return share >= 0.3 if share is not None else len(title_key(job["title"]).split()) >= 4


def on_board(job, url, sure=True):
    """The form of this job on a careers page. None when it isn't there, False when the page itself can't be read.
    sure: the company itself led here. Otherwise it may be a namesake's page, so the text has to agree too."""
    kind, slug = boards.read_board(url)
    found = _board_jobs(url)
    if not found:
        return False
    marks = [(titled(job["title"], f["title"]), f) for f in found]
    best = max((m for m, _ in marks), default=0)
    hits = [f for m, f in marks if m == best] if best else []
    if len(hits) > 1:
        texts = [(finder.alike(job.get("description"), finder._with_text(kind, slug, f)["description"]) or 0, i, f) for i, f in enumerate(hits[:6])]
        place = set(finder.plain(job.get("location")).split()) - {"remote", "only", "and", "or"}
        texts = [(s + 0.2 * bool(place & set(finder.plain(f["location"]).split())), i, f) for s, i, f in texts]
        hits = [max(texts)[2]] if max(texts)[0] >= 0.3 or best == 1 else []
    elif hits and best < 1:
        share = finder.alike(job.get("description"), finder._with_text(kind, slug, hits[0])["description"])
        hits = hits if share is None or share >= 0.3 else []
    if not hits or not sure and not _backed(job, finder._with_text(kind, slug, hits[0])["description"]):
        return None
    return finder.address(kind, slug, hits[0]) or hits[0]["url"]


GUESSES = (*finder.LISTS.values(), "https://{}.recruitee.com/", "https://{}.teamtailor.com/", "https://{}.bamboohr.com/", "https://{}.breezy.hr/", "https://ats.rippling.com/{}/jobs")


SHARDS = (5, 1, 3, 12, 501, 503, 2, 10, 103, 108, 115)  # Workday spreads its customers over these


def workday_sites(slug):
    """The lists of jobs that a company with this name has on Workday, as its robots.txt names them."""
    key = ("workday", slug)
    with _lock:
        lock = _list_lock.setdefault(key, threading.Lock())
    with lock:
        if key not in _lists:
            _lists[key] = []
            for n in SHARDS:
                try:
                    text = _open(f"https://{slug}.wd{n}.myworkdayjobs.com/robots.txt")[1]
                except (OSError, ValueError):
                    continue
                _lists[key] = [u for u in re.findall(r"(?im)^sitemap:\s*(https://\S+)", text) if re.match(rf"https://{slug}\.wd{n}\.myworkdayjobs\.com/", u, re.I)][:4]
                break
        return _lists[key]


class Walk:
    """One job's way from its listing to its form."""

    def __init__(self, job):
        self.job, self.left, self.seen, self.blocked, self.gone, self.shut = job, PAGES, {}, "", False, []
        self.miss = []  # careers pages under the company's name that lack this job
        self.board = bare_host(safe(job.get("url")) or "")  # where the listing is: its own pages are not the form

    def page(self, url):
        if self.left <= 0 or url in self.seen:
            return self.seen.get(url)
        self.left -= 1
        self.seen[url] = None
        try:
            self.seen[url] = read(url)
        except Blocked as e:
            self.blocked = self.blocked or e.url
            self.seen[url] = (e.url, "") if known_form(e.url) or any(p.search(e.url) for p, _ in FORMS) else None
        except Refused:
            self.blocked = self.blocked or url
        except (OSError, ValueError, UnicodeError):
            pass
        return self.seen[url]

    def done(self, url, how, account=False):
        return {"url": url, "how": how, "account": account}

    def settle(self, url, how, hops=2):
        """Where a link that may be this job's own leads: its form, or None."""
        found = self._settle(url, how, hops)
        return None if found and bare_host(found["url"]) == self.board else found

    def _settle(self, url, how, hops):
        fixed = known_form(url)
        if fixed:
            return self.done(fixed, how)
        got = self.page(url)
        if not got:
            return None
        at, text = got
        fixed = known_form(at)
        if fixed:
            return self.done(fixed, how)
        for pattern, account in FORMS:
            if pattern.search(at) and (not text or not GONE.search(words(text[:200000])[:3000])):
                return self.done(at, how, account)
        if names_job(text, self.job["title"]):
            direct = {known_form(u) for u, _, _ in links(text, at)} | {known_form(html.unescape(u)) for u in re.findall(r'<iframe[^>]+src="([^"]+)"', text)} - {None}
            direct.discard(None)
            if len(direct) == 1:
                return self.done(direct.pop(), how)
            jid = re.search(r"gh_jid=(\d+)", at)
            for b in boards_in(text):
                if jid and boards.read_board(b)[0] == "greenhouse":
                    return self.done(f"https://job-boards.greenhouse.io/embed/job_app?for={boards.read_board(b)[1]}&token={jid[1]}", how)
            if GONE.search(words(text)[:6000]) and not re.search(r"<form\b", text, re.I):
                self.gone = True
                return None
            onward = [u for u, name, _ in links(text, at) if APPLY.search(name) and u.split("#")[0] != at.split("#")[0]]
            if len(set(onward)) == 1 and hops:
                further = self.settle(onward[0], how, hops - 1)
                if further:
                    return further
            if re.search(r"<input[^>]+type=[\"']?file|<form\b[^>]*>(?:(?!</form).)*(resume|cv|email)", text, re.S | re.I) or onward or re.search(r">\s*(apply|bewerben|postuler)\b", text, re.I):
                return self.done(at, how)
        return self.careers(at, text, how) if hops else None

    def careers(self, at, text, how, hops=2):
        """From any page of a company to this job on it, or on the careers site it uses."""
        for b in boards_in(text):
            got = on_board(self.job, b)
            if got:
                return self.done(got, how)
            if got is None:
                self.shut.append(b)
        for host, name in list(dict.fromkeys(WORKDAY.findall(text)))[:2]:
            url = self.workday(f"https://{host}/{name}/siteMap.xml")
            if url:
                return self.done(url, how, True)
        here = links(text, at)
        for u, name, _ in here:
            if titled(self.job["title"], name) or (len(title_key(self.job["title"]).split()) >= 2 and name.lower().startswith(self.job["title"].lower())):
                got = self.settle(u, how, 1)
                if got:
                    return got
        if hops:
            onward = [(u, n) for u, n, _ in here if (CAREERS.search(n) and len(n) < 45 or re.search(r"/(careers?|jobs?|join-us|work-with-us|karriere)/?$|^https://(careers|jobs)\.", u, re.I)) and u not in self.seen]
            onward.sort(key=lambda x: (not re.search(r"open|current|all|view|see", x[1], re.I) if hops < 2 else 0, not re.search(r"career|jobs|join|karriere", x[0], re.I)))
            for u, _ in list(dict.fromkeys(onward))[:2]:
                got = self.page(u)
                if got and got[1]:
                    found = self.careers(got[0], got[1], how, hops - 1)
                    if found:
                        return found
        return None

    def trust(self, url):
        """Where the listing's own Apply link goes, when the page there can't be read or is only filled in by its scripts."""
        got = self.seen.get(url)
        at = got[0] if got else self.blocked if self.blocked and bare_host(self.blocked) != self.board else url
        if self.gone or self.shut or bare_host(at) == self.board or urlsplit(at).path.strip("/") in ("", "careers", "jobs") or re.search(r"/(login|signin|sign-in|signup|register|authenticate)\b", at):
            return None
        if got and got[1] and GONE.search(words(got[1])[:4000]):
            self.gone = True
            return None
        return self.done(at, "link", any(p.search(at) and account for p, account in FORMS))

    def company(self, site):
        """The company's own site, then the usual addresses of a careers page there."""
        host = bare_host(site)
        got = self.page(f"https://{urlsplit(site).hostname}/")
        found = self.careers(*got, "company") if got and got[1] else None
        for tail in ("careers", "jobs"):
            if found or self.shut:
                break
            got = self.page(f"https://{urlsplit(got[0] if got else site).hostname}/{tail}")
            found = self.careers(*got, "company", 1) if got and got[1] else None
        if not found and not self.shut:  # careers pages that only their scripts fill in still list their jobs for search engines
            hosts = [h for h in dict.fromkeys(urlsplit(g[0]).hostname for g in self.seen.values() if g) if bare_host("https://" + h).endswith(host)]
            for h in sorted(hosts, key=lambda h: not re.match(r"careers?\.|jobs?\.", h))[:2]:
                self.left = max(self.left, 2)
                got = self.page(f"https://{h}/sitemap.xml")
                url = in_address(self.job["title"], re.findall(r"<loc>\s*(https://[^<\s]+)", got[1])) if got else None
                found = found or (self.settle(url, "company", 1) if url and safe(url) else None)
        return found or self.guess(host.split(".")[0])

    def guess(self, *more):
        """The careers sites most companies use, by the company's name."""
        slugs = list(dict.fromkeys([s for s in more if len(s) > 2] + finder.slugs(self.job.get("company") or "")))
        for slug in slugs:
            for base in GUESSES:
                got = on_board(self.job, base.format(slug), sure=False)
                if got:
                    return self.done(got, "name")
                if got is None and slug == finder.slugs(self.job.get("company") or "")[0]:
                    self.miss.append(base.format(slug))
        if self.miss:
            return None
        for slug in dict.fromkeys(s.replace("-", "") for s in slugs):
            for site in workday_sites(slug):
                url = self.workday(site)
                if url:
                    try:
                        text = " ".join(str(p.get("description") or "") for p in _data(read(url)[1]))
                    except OSError:
                        continue
                    if _backed(self.job, reader.to_text(text)):
                        return self.done(url, "name", True)
        return None

    def workday(self, site):
        """This job in the list that a Workday careers site publishes for search engines."""
        with _lock:
            lock = _list_lock.setdefault(site, threading.Lock())
        with lock:
            if site not in _lists:
                try:
                    _lists[site] = re.findall(r"<loc>\s*(https://[^<\s]+)", read(site)[1])
                except (OSError, ValueError):
                    _lists[site] = []
        return in_address(self.job["title"], _lists[site])


def follow(job):
    """{"url", "how", "account"} of a job's form, or {"url": None, "why"}: gone, blocked or lost.

    absent: the same for a list found by the company's name.
    gone: the company's list of jobs was read and this one isn't on it, or its page says so. blocked: the listing lets only a person
    through, so "at" is where the person's own browser starts. lost: no way was found."""
    walk = Walk(job)
    found, site, listing, mail, post = None, None, safe(job.get("url")), "", job.get("description") or ""
    named = list(dict.fromkeys(filter(None, (safe(u.rstrip(".,;")) for u in re.findall(r"https?://[^\s<>\"')\]]+", post)))))
    sure = {known_form(u) for u in named} - {None}
    if len(sure) == 1:
        found = walk.done(sure.pop(), "text")
    many = walk.board == "news.ycombinator.com"  # one post there often holds several jobs
    if many and not found:
        for u in named[:4]:
            if boards.read_board(u):
                return {"url": None, "why": "many", "at": u}
    if not found and not many and listing:
        got = walk.page(listing)
        if not (got and got[1]) and walk.blocked and bare_host(walk.blocked) != walk.board:  # the board passes visitors straight on
            found = walk.trust(listing)
        if got and got[1]:
            at, text = got
            here = bare_host(at)
            if here != walk.board:
                found = walk.settle(at, "listing") or walk.trust(listing)
            site = company_site(text, at)
            own = []
            for u, n, tag in links(text, at):
                if APPLY.search(n) and not re.search(r"sign(up|in)|register|login|premium|/join\b|copilot|auto-?apply|//(\w+\.)?(linkedin|facebook|x|twitter)\.com", u, re.I):
                    if bare_host(u) != here or re.search(r"/apply|/go/|/out\b|/l/", urlsplit(u).path, re.I):
                        own.append(re.sub(r"\?ch=\w+$", "", u))
            for u in list(dict.fromkeys(own))[:2]:
                found = found or walk.settle(u, "listing") or walk.trust(u)
            mail = (re.search(r"""href=["']mailto:([\w.+-]+@[\w.-]+)[^>]*>(?:(?!</a>).)*(?:apply|@)""", text, re.S | re.I) or [0, ""])[1]
            if not found and any(p.get("directApply") in (True, "True", "true") for p in _data(text)):
                found = walk.done(at, "board")
    for u in [] if found else named[:3]:
        got = walk.page(u)
        if got and got[1] and names_job(got[1], job["title"]):
            found = found or walk.settle(u, "text")
    if not found and not walk.gone and not many:
        found = walk.company(site) if site else walk.guess()
        if not found and not site:
            for slug in finder.slugs(job.get("company") or "")[:1]:
                found = walk.company(f"https://{slug}.com/")
                walk.shut = []  # a guessed site may be another company's, so what it lacks proves nothing
    if found:
        return found
    mail = mail or next((m[1] for m in MAIL.finditer(post) if not re.search(r"accommodat|accessib|privacy|askhr|benefit|abuse|fraud|security|legal", m[0], re.I)), "")
    why = "gone" if walk.gone or walk.shut else "absent" if walk.miss and not mail else "email" if mail else "blocked" if walk.blocked else "lost"
    return {"url": None, "why": why, "at": mail if why == "email" else walk.blocked or listing, "shut": (walk.shut or walk.miss)[:2]}


# ---------- in the background ----------

WORKERS, BATCH, AGAIN = 12, 200, 14  # jobs followed side by side, jobs in one go, days until a job without a form is tried again


def waiting(store, boards_known, most=BATCH):
    """Jobs without a known form that were not followed lately, best first."""
    cut = (datetime.now(timezone.utc) - timedelta(days=AGAIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for j in store.rows("SELECT id, title, company, url, form, source, location, description FROM jobs WHERE COALESCE(form,'')='' AND blocked=0 AND status IN ('inbox','shortlist','ready') "
                        "AND id NOT IN (SELECT job_id FROM trails WHERE at>?) ORDER BY status='inbox', score DESC, id DESC", (cut,)):
        if not apply.apply_url(j, boards_known):
            out.append(j)
            if len(out) == most:
                break
    return out


def look(app, most=BATCH):
    """Follows a batch of listings to their forms. Returns how many were found."""
    from .applyqueue import _boards
    todo, lock, count = waiting(app.store, _boards(app), most), threading.Lock(), [0]

    def work():
        while True:
            with lock:
                if not todo:
                    return
                job = todo.pop(0)
            try:
                got = follow(job)
            except Exception as e:  # one odd page must not stop the others
                got = {"url": None, "why": "lost", "at": f"{type(e).__name__}"}
            with app.store.together():
                app.store.run("INSERT INTO trails VALUES (?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET at=excluded.at, why=excluded.why, place=excluded.place",
                              (job["id"], now(), got.get("why") or got["how"], got.get("at") or ""))
                if got["url"]:
                    app.store.run("UPDATE jobs SET form=? WHERE id=?", (got["url"], job["id"]))
            with lock:
                count[0] += bool(got["url"])
    threads = [threading.Thread(target=work, daemon=True) for _ in range(WORKERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with _lock:  # the lists of a day ago are no use, and some are many megabytes
        for kept in (_lists, _list_lock, _rules, _locks):
            kept.clear()
    return count[0]
