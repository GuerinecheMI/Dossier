"""Employers' answers in one place, read from the person's own mailbox.

Off until the person gives their address and an app password. Then it looks in the inbox every half hour, without changing anything there, for
answers to applications they sent. Only those are kept. Everything else is forgotten as soon as it has been looked at, and nothing is passed on.
What an answer says is worked out with plain rules, and nothing moves until the person presses the button. The contract is docs/replies.md.
"""
import re
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

from . import core
from .core import Refused
from .db import SENT, now

MAILBOX = "mailbox"  # in the store and private: {"host", "port", "user", "password", "at", "error", "stopped"}. Never in a backup
EVERY, FIRST, AGAIN = 30 * 60, 60, 14  # seconds between looks, days looked back the first time, and after that
MOST, BATCH, BODY, KEEP, TIMEOUT = 3000, 100, 200_000, 6000, 30
SERVERS = {**dict.fromkeys(("gmail.com", "googlemail.com"), "imap.gmail.com"), **dict.fromkeys(("yahoo.com", "ymail.com", "yahoo.fr", "yahoo.co.uk"), "imap.mail.yahoo.com"),
           **dict.fromkeys(("icloud.com", "me.com", "mac.com"), "imap.mail.me.com"), "aol.com": "imap.aol.com", "zoho.com": "imap.zoho.com", "fastmail.com": "imap.fastmail.com",
           "gmx.com": "imap.gmx.com", "gmx.de": "imap.gmx.net", "gmx.net": "imap.gmx.net", "web.de": "imap.web.de", "orange.fr": "imap.orange.fr", "yandex.com": "imap.yandex.com"}
MICROSOFT = re.compile(r"@(outlook|hotmail|live|msn)\.", re.I)
KINDS = {"interview": "Interview", "offer": "Offer", "rejected": "They said no", "task": "Test or task", "received": "They got it", "other": "Message"}
MOVES = {"interview": "interview", "offer": "offer", "rejected": "rejected"}

# Hiring systems write for the employer, so the company is in the name or the subject and not in the address.
SYSTEMS = re.compile(r"(?:^|\.)(greenhouse(?:-mail)?\.io|lever\.co|ashbyhq\.com|workable(?:mail)?\.com|smartrecruiters\.com|myworkday(?:jobs)?\.com|workday\.com|teamtailor(?:-mail)?\.com|bamboohr\.com|"
                     r"recruitee\.com|personio\.(?:de|com)|breezy(?:-mail)?\.(?:hr|com)|icims\.com|jobvite\.com|successfactors\.(?:com|eu)|pinpointhq\.com|rippling\.com|homerun\.(?:co|hr)|join\.com|"
                     r"hackerrank(?:forwork)?\.com|codility\.com|testgorilla\.com|calendly\.com|goodtime\.io)$", re.I)
CUE = re.compile(r"\b(application|applying|applied|applicant|interview|candidate|candidacy|candidature|entretien|bewerbung|recruit\w*|hiring|talent|next steps?|position|role|vacancy|job|assessment|"
                 r"coding (?:test|challenge)|take[- ]home|offer|your cv|your resume)\b", re.I)
STRONG = re.compile(r"\b(your (?:recent )?(?:application|candidacy|interest in|cv|resume)|you(?:'ve| have)? applied|for applying|interview|candidature|bewerbung|hiring (?:team|manager)|take[- ]home|recruit(?:er|ing|ment) team)\b", re.I)


# ---------- what an answer says ----------

IF = re.compile(r"\b(if (?:you|your|we|there|it|selected|shortlisted|successful)|should (?:you|your|we|there)\b.{0,60}\b(?:match|fit|be|decide|selected)|(?:only|those|candidates|applicants) (?:who|that|selected|shortlisted)|in case|once we|may (?:be )?(?:contact|invite)|si votre|falls)\b", re.I)
SAYS = [(kind, re.compile(words, re.I)) for kind, words in (
    ("rejected", r"\b(unfortunately|regret to|(?:decided|chosen|chose|opted|going) (?:not )?to (?:not )?(?:move forward|proceed|progress|go|pursue|continue)(?: ahead)?(?: forward)? with (?:other|another|different)|"
                 r"(?:not|n't|unable to|won't be) (?:to )?(?:be )?(?:mov(?:e|ing) (?:you )?(?:forward|ahead)|proceed\w*|progress\w*|tak(?:e|ing) your|pursu\w*|advanc\w*|select\w*|continu\w*|offer\w* you|invit\w* you)|"
                 r"(?:not|n't) (?:been |currently |in a position |able |going )+(?:to )?(?:offer|select\w*|invite|proceed|move forward|progress|pursue|consider)|(?:forward|proceed|ahead|progress) with candidates|"
                 r"(?:pursu\w+|cho(?:se|sen)|select\w*|decided on|proceed with|going with) (?:an)?other (?:candidate|applicant)s?|(?:other|another) candidates?(?: whose| who| with)|(?:position|role|vacancy) (?:has been|is|was) (?:now )?(?:filled|closed|cancel\w*)|no longer (?:under consideration|considering|hiring|available)|"
                 r"not (?:a|the right) (?:match|fit)|not successful|unsuccessful|malheureusement|(?:n'a|n'avons) pas (?:été )?retenu|ne pouvons (?:pas )?donner suite|leider)\b"),
    ("offer", r"\b((?:pleased|delighted|happy|excited|thrilled|like) to (?:formally )?(?:offer|extend) you|(?:job|employment) offer(?: letter)?|offer (?:letter|of employment)|offer you (?:the|a) (?:position|role|job|contract))\b"),
    ("task", r"\b(take[- ]home|(?:coding|technical|online|skills?|programming|written|practical) (?:test|challenge|assessment|exercise|task)|complete (?:the|this|an?|your) (?:\w+ )?(?:assessment|test|exercise|challenge|task)|(?:hackerrank|codility|testgorilla))\b"),
    ("interview", r"\b((?:invite|inviting|invited) you (?:to|for)|(?:schedule|arrange|book|set up|organi[sz]e|plan) (?:an? |the |your |some )?(?:\w+[- ]){0,3}(?:interview|call|chat|conversation|meeting|time|slot)|(?:pick|choose|select|find|book) a (?:time|slot|date)|"
                  r"(?:let (?:us|me) know|share|send (?:us|me)|what is|what's) your availab\w+|when (?:are|would) you (?:be )?(?:free|available)|interview (?:invitation|confirmation|is (?:scheduled|confirmed))|(?:invitation|invite) (?:to|for) (?:an? |your )?(?:\w+[- ]){0,2}interview|"
                  r"would (?:love|like) to (?:speak|talk|chat|meet|interview|get to know)|calendly\.com|convenir d'un (?:entretien|rendez-vous)|(?:einladung|einladen) zum)\b"),
    ("received", r"\b((?:thank you|thanks) (?:so much |very much )?for (?:applying|your (?:application|interest|submission|recent application)|submitting)|(?:we(?:'ve| have)?|has been|was|been) (?:successfully )?received|received your (?:application|cv|resume)|"
                 r"application (?:received|confirmation|submitted)|will (?:be )?review\w*|bien reçu|merci (?:de|pour) (?:votre|l'intérêt)|eingangsbestätigung)\b"))]


def kind_of(subject, body):
    """What an answer says: one of KINDS. A sentence that only says what may happen ("If we like it, we'll invite you") doesn't count."""
    text = re.sub(r"[ \t]+", " ", (subject + ".\n" + body[:5000]).replace("’", "'"))
    text = re.sub(r"(?<=[^\n.!?:])\n(?=[^\n\s-])", " ", text)  # lines that a mail program broke
    sure = "\n".join(x for x in re.split(r"(?<=[.!?])\s+|\n+", text) if not IF.search(x))
    said = [kind for kind, words in SAYS if words.search(sure)]
    if "rejected" in said and "interview" in said and not re.search(r"other|another|different|filled|not (?:be )?(?:mov|proceed|progress|select|success)|regret|no longer", sure, re.I):
        said.remove("rejected")  # "Unfortunately I'm away on Monday. When are you free?"
    return said[0] if said else "other"


# ---------- which application it is about ----------

LEGAL = re.compile(r"[,.]?\s+(?:inc|llc|ltd|limited|gmbh|ag|sa|sas|sarl|bv|b\.v|plc|corp|corporation|company|co|group|holding|oy|ab|as|srl|pty|labs?|technologies|careers|jobs|hiring team|team)\.?$", re.I)
_flat = lambda s: re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", s).lower())


def _bare(company):
    name = " ".join((company or "").split())
    while LEGAL.search(name) and len(LEGAL.sub("", name)) > 2:
        name = LEGAL.sub("", name)
    return name


def _named(company, text):
    """The company's name in a text. A short or everyday one, such as Box, needs its capitals."""
    name = _bare(company)
    if len(name) < 2:
        return False
    if len(name) > 6 or " " in name:
        return core.has_term(name, text)
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", text) is not None


def _own(company, domain):
    """Whether this address belongs to the company: jobs@mail.acme.com and Acme Networks."""
    name, parts = _flat(_bare(company)), domain.lower().split(".")
    labels = [re.sub(r"[^a-z0-9]", "", x) for x in parts[:-1]]
    return bool(name) and any(x == name or len(x) >= 5 and (name.startswith(x) or x.startswith(name) and len(name) >= 5) for x in labels if x not in ("mail", "email", "jobs", "careers", "notifications"))


def fits(head, job):
    """How surely a message is about an application, from its sender and subject: 0 not at all, 1 if the text agrees, 2 and more surely."""
    domain, said = head["address"].rpartition("@")[2], head["sender"] + "\n" + head["subject"]
    if head["at"] < _back(job["applied_at"], 1):  # it was there before the application
        return 0
    system, own, named = bool(SYSTEMS.search(domain)), _own(job["company"], domain), _named(job["company"], said)
    titled = len(job["title"]) > 5 and core.has_term(job["title"], head["subject"])
    if named and (system or own or CUE.search(head["subject"]) or CUE.search(head["sender"])) or own and CUE.search(head["subject"]):
        return 3 if titled else 2
    if titled and not head["bulk"]:
        return 2 if own or system else 1
    return 1 if own and not head["bulk"] or system else 0


def _back(at, days):
    try:
        return (datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ") - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return "9999"


def about(head, jobs, body=None):
    """The application a message is about, or None. Without a body, also those that the text still has to settle."""
    best = []
    for job in jobs:
        n = fits(head, job)
        if n == 1 and body is not None:
            n = 2 if _named(job["company"], head["sender"] + "\n" + head["subject"] + "\n" + body) and STRONG.search(head["subject"] + "\n" + body) else 0
        if n:
            exact = len(job["title"]) > 5 and core.has_term(job["title"], head["subject"] + "\n" + (body or ""))
            best.append((n, exact, job["applied_at"] or "", job["id"], job))
    return max(best, key=lambda x: x[:4])[4] if best else None


# ---------- reading messages ----------

def _plain(value, limit):
    try:
        value = str(make_header(decode_header(str(value or ""))))
    except (ValueError, LookupError, UnicodeError):
        value = str(value or "")
    return "".join(c for c in " ".join(value.split()) if c.isprintable())[:limit]


def read_head(raw):
    m = message_from_bytes(raw)  # the older policy: a broken header doesn't raise
    name, address = parseaddr(_plain(m.get("From"), 400))
    try:
        when = parsedate_to_datetime(str(m.get("Date")))
        at = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError, OverflowError):
        at = datetime.now(timezone.utc)
    return {"sender": name or address, "address": address.lower()[:200], "subject": _plain(m.get("Subject"), 300) or "(no subject)", "at": min(at.strftime("%Y-%m-%dT%H:%M:%SZ"), now()),
            "mid": _plain(m.get("Message-ID"), 300), "bulk": bool(m.get("List-Unsubscribe")) and not SYSTEMS.search(address.rpartition("@")[2].lower())}


QUOTED = re.compile(r"^(?:>.*|On .{5,120} wrote:|Le .{5,120} a écrit ?:|Am .{5,120} schrieb.*:|-{3,} ?(?:Original Message|Forwarded message) ?-{3,}|_{10,})$", re.I)


def read_body(raw):
    """The text of a message, without what it quotes."""
    m, found = message_from_bytes(raw, policy=policy.default), {}
    for part in m.walk():
        kind = part.get_content_type()
        if kind in ("text/plain", "text/html") and kind not in found and part.get_content_disposition() != "attachment":
            try:
                found[kind] = part.get_content()
            except (LookupError, ValueError, KeyError, AttributeError):
                found[kind] = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    text = found.get("text/plain") or ""
    if len(text.strip()) < 20 and found.get("text/html"):
        text = core.to_text(re.sub(r"<!--.*?-->|<head\b.*?</head>", " ", found["text/html"], flags=re.S | re.I))
    lines = []
    for line in text.replace("\r", "").split("\n"):
        if QUOTED.match(line.strip()) and any(x.strip() for x in lines):
            break
        lines.append(line.rstrip())
    text = re.sub(r"\n{3,}", "\n\n", re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad\u034f]", "", "\n".join(lines))).strip()
    return text[:KEEP]


# ---------- the mailbox ----------

def possible():
    """The full extension can't open a mail connection, so port.py turns this off there."""
    return True


def _open(box):
    """A signed-in connection that can only read."""
    import imaplib
    import ssl
    if box["port"] == 993 or box["host"] not in ("127.0.0.1", "localhost"):
        con = imaplib.IMAP4_SSL(box["host"], box["port"], ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
    else:  # only on this computer may a password travel unprotected
        con = imaplib.IMAP4(box["host"], box["port"], timeout=TIMEOUT)
    try:
        con.login(box["user"], box["password"])
        if con.select("INBOX", readonly=True)[0] != "OK":
            raise OSError("No inbox")
    except BaseException:
        con.shutdown()
        raise
    return con


def _fetch(con, uids, what):
    """{uid: bytes} for one part of some messages. PEEK leaves them unread."""
    out = {}
    for i in range(0, len(uids), BATCH):
        state, data = con.uid("FETCH", b",".join(uids[i:i + BATCH]).decode(), f"(UID {what})")
        for at, row in enumerate(data if state == "OK" else []):
            if isinstance(row, tuple):
                after = data[at + 1] if at + 1 < len(data) and isinstance(data[at + 1], bytes) else b""  # some servers name the message after its text
                found = re.search(rb"\bUID (\d+)", row[0]) or re.search(rb"\bUID (\d+)", after)
                if found:
                    out[found[1]] = row[1]
    return out


MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()  # strftime would use the computer's language


def read_inbox(con, jobs, known, since):
    """[(head, body, job)] of the messages that answer one of these applications."""
    state, data = con.uid("SEARCH", None, "SINCE", f"{since.day}-{MONTHS[since.month - 1]}-{since.year}")
    if state != "OK":
        raise OSError("The mailbox didn't answer the search")
    uids, out = (data[0] or b"").split()[-MOST:], []
    heads = {uid: read_head(raw) for uid, raw in _fetch(con, uids, "BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID LIST-UNSUBSCRIBE)]").items()}
    maybe = [uid for uid, head in heads.items() if head["mid"] not in known and about(head, jobs)]
    for uid in maybe:
        body = read_body(_fetch(con, [uid], f"BODY.PEEK[]<0.{BODY}>").get(uid, b""))
        job = about(heads[uid], jobs, body)
        if job:
            out.append((heads[uid], body, job))
    return out


def _box(app):
    found = app.store.get(MAILBOX)
    return found if isinstance(found, dict) and found.get("password") else {}


def _note(app, box, **change):
    """Writes down how a look went, unless the mailbox was changed or removed meanwhile."""
    with app.store.lock:
        here = _box(app)
        if here and (here["user"], here["password"]) == (box["user"], box["password"]):
            app.store.put(MAILBOX, {**here, **change})


def look(app):
    """Reads the inbox once. Never called with the store locked."""
    box, store = _box(app), app.store
    with store.lock:
        if not box or getattr(app, "reading_mail", False):
            return
        app.reading_mail = True
    try:
        jobs = store.rows(f"SELECT id, title, company, applied_at FROM jobs WHERE status IN ({','.join('?' * len(SENT))}) AND applied_at IS NOT NULL AND COALESCE(company,'')<>''", SENT)
        known = {r["mid"] for r in store.rows("SELECT mid FROM replies")}
        if jobs:
            since = datetime.now(timezone.utc) - timedelta(days=AGAIN if box.get("at") else FIRST)
            con = _open(box)
            try:
                found = read_inbox(con, jobs, known, since)
            finally:
                try:
                    con.logout()
                except Exception:  # it's only a goodbye
                    pass
            with store.lock:
                if (_box(app).get("user"), _box(app).get("password")) != (box["user"], box["password"]):
                    return
                for head, body, job in sorted(found, key=lambda x: x[0]["at"]):
                    if head["address"] != box["user"].lower():
                        keep(store, job["id"], head, body)
        _note(app, box, at=now(), error="", stopped=False)
    except Exception as e:
        refused = type(e).__name__ == "error"  # imaplib's own word for a server that said no
        _note(app, box, error=_why(box, e), stopped=refused, tried=now())
    finally:
        app.reading_mail = False


def _why(box, e):
    if type(e).__name__ == "error":
        return f"{box['host']} didn't accept the address and password" + (". Gmail needs an app password, not your usual one" if "gmail" in box["host"] else "")
    return f"No answer from {box['host']} ({type(e).__name__}). Check the server's name and your connection"


def keep(store, job_id, head, body):
    """Adds one answer, and a line to the history of its application."""
    kind = kind_of(head["subject"], body)
    with store.together():
        mid = head["mid"] or f"{head['address']}|{head['at']}|{head['subject']}"
        if not store.run("INSERT OR IGNORE INTO replies (job_id, mid, at, sender, address, subject, body, kind) VALUES (?,?,?,?,?,?,?,?)",
                         (job_id, mid, head["at"], head["sender"], head["address"], head["subject"], body, kind)).rowcount:
            return
        last = store.rows("SELECT at FROM history WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,))
        at = max(head["at"], last[0]["at"] if last else "")  # the history is read from its newest entry, so times in it only go forward
        store.run("INSERT INTO history (job_id, at, what) VALUES (?,?,?)", (job_id, at, f"Email from {head['sender']}: {KINDS[kind].lower() if kind != 'other' else head['subject']}"))


def due(app):
    box = _box(app)
    if not box or box.get("stopped") or app.practice or not possible():
        return False
    last = max(box.get("at") or "", box.get("tried") or "")
    return last <= (datetime.now(timezone.utc) - timedelta(seconds=EVERY)).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------- the interface ----------

def server_of(address):
    return SERVERS.get(address.rpartition("@")[2].lower(), "")


def setup(app, body):
    """Saves the mailbox after signing in to it once. An empty address forgets it."""
    user, password = (str(body.get(k) or "").strip()[:200] for k in ("user", "password"))
    if not user:
        with app.store.lock:
            app.store.put(MAILBOX, {})
        return view(app)
    if app.practice:
        raise Refused("The practice copy doesn't read real mail", 400)
    if not possible():
        raise Refused("The full extension can't read a mailbox. The Dossier app can", 400)
    if MICROSOFT.search(user):
        raise Refused("Microsoft no longer lets programs read Outlook and Hotmail with a password. You can forward those emails to a mailbox that works", 400)
    host, port = str(body.get("host") or "").strip()[:200] or server_of(user), body.get("port") or 993
    if "@" not in user or not password:
        raise Refused("Type your email address and its app password", 400)
    if not re.fullmatch(r"[A-Za-z0-9.-]+", host) or type(port) is not int or not 0 < port < 65536:
        raise Refused("Type your provider's incoming mail (IMAP) server too. Its help pages name it", 400)
    box = {"host": host, "port": port, "user": user, "password": password.replace(" ", "") if host.endswith(("gmail.com", "yahoo.com")) else password, "at": "", "error": "", "stopped": False}
    try:
        _open(box).logout()
    except Exception as e:
        raise Refused(_why(box, e), 400)
    with app.store.lock:
        app.store.put(MAILBOX, box)
    start(app)
    return view(app)


def start(app):
    threading.Thread(target=look, args=(app,), daemon=True).start()
    time.sleep(0.05)  # so that the reply already says it's looking


def unread(store):
    return store.rows("SELECT COUNT(*) n FROM replies WHERE seen=0 AND hidden=0 AND job_id IN (SELECT id FROM jobs)")[0]["n"]


def _suggest(kind, status):
    """The folder an answer points to, when the application isn't there or further."""
    to = MOVES.get(kind)
    return to if to and status in ("applied", "interview") and to != status else ""


def rows(app, where="1", args=()):
    found = app.store.rows(f"SELECT id, job_id, mid, at, sender, address, subject, body, kind, seen FROM replies WHERE hidden=0 AND {where} ORDER BY at DESC, id DESC LIMIT 500", args)
    jobs = {j["id"]: j for i in range(0, len(found), 500) for j in app.store.listed(f"id IN ({','.join('?' * len(found[i:i + 500]))})", [r["job_id"] for r in found[i:i + 500]])}
    box, out = _box(app), []
    for r in found:
        job, kind = jobs.get(r["job_id"]), r["kind"] if r["kind"] in KINDS else "other"
        if job:
            mid = str(r.pop("mid")).strip("<>")
            out.append({**r, "seen": bool(r["seen"]), "kind": kind, "says": KINDS[kind], "to": _suggest(kind, job["status"]), "gmail": mid if "gmail" in box.get("host", "") and "@" in mid and "|" not in mid else "",
                        "job": {k: job[k] for k in ("id", "title", "company", "status", "logo")}})
    return out


def view(app):
    box = _box(app)
    return {"possible": possible() and not app.practice, "user": box.get("user", ""), "host": box.get("host", ""), "at": box.get("at", ""), "error": box.get("error", ""),
            "looking": bool(getattr(app, "reading_mail", False)), "replies": rows(app), "unread": unread(app.store),
            "sent": app.store.rows(f"SELECT COUNT(*) n FROM jobs WHERE status IN ({','.join('?' * len(SENT))})", SENT)[0]["n"]}


def api(app, method, path, body):
    """The reply, or None when the route isn't one of these."""
    if path != "/api/replies" and not path.startswith("/api/replies/"):
        return None
    what = path.removeprefix("/api/replies").strip("/")
    if (method, what) == ("GET", ""):
        return view(app)
    if (method, what) == ("POST", "mailbox"):
        return setup(app, body)
    if (method, what) == ("POST", "look"):
        if not _box(app):
            raise Refused("Connect your mailbox first", 400)
        start(app)
        return view(app)
    if (method, what) == ("POST", "seen"):
        app.store.run("UPDATE replies SET seen=1")
        return {}
    if method == "POST" and re.fullmatch(r"\d{1,18}", what):
        if body.get("hidden") is True:  # not about this job: its text goes, and its id stays so that it isn't added again
            app.store.run("UPDATE replies SET hidden=1, seen=1, body='', subject='', sender='', address='' WHERE id=?", (int(what),))
        elif body.get("kind") in KINDS:
            app.store.run("UPDATE replies SET kind=? WHERE id=?", (body["kind"], int(what)))
        else:
            raise Refused("Nothing to change", 400)
        return {}
    raise Refused("Not found", 404)
