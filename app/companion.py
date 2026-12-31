"""The LinkedIn companion: rates the job the person is looking at, and drafts a message to the people hiring for it.

The extension reads what is on the person's screen and sends it here (extension/linkedin.js). The person sends a draft themselves, unless they
turned on sending: then an email goes out from here, and a LinkedIn message from the extension (extension/linkedin_send.js), within the limits
below. The contract is docs/companion.md.
"""
import html
import json
import re
import time
from email.message import EmailMessage
from urllib.parse import urlsplit

from . import ai, core, skills, sources, trail, writer
from .core import Refused
from .db import now, url_key

LIKED = 65          # out of 100, unless the person chose otherwise in the panel
WORTH_ASKING = 35   # the AI is only asked about jobs the plain score doesn't already rule out
DAILY_READS = 200   # jobs the AI may be asked about in a day, so a long scroll can't run up a bill
NOTE_LIMIT = 200    # characters of a note on a free LinkedIn account's connection request
CHEAP = {"anthropic": "claude-haiku-5-5"}  # rating and short messages don't need the big model
KEY = "outreach"    # in the store: {job id: {"people": [...], "emails": [...]}}. It is in backups, and wiped with everything else
# Sending by itself. Both stores are private: never in a backup, so restoring one can't turn sending on.
SEND = "companion_send"  # {"linkedin": bool, "email": bool}, off until the person turns it on
MAIL = "mail"            # {"host", "port", "user", "password"}
PER_DAY = {"linkedin": 10, "email": 20}
GAP = {"linkedin": 120, "email": 30}  # seconds between two that go by themselves

FIT = f"""You judge how good a job is for one person, from 0 to 100.
{writer.TRUTH}
Weigh whether the work is what they look for, whether the FACTS show what the post requires, and whether the level, language and place allow them.
80 or more means: they should apply today. Below 50 means: not worth their time.
"opening" is false when the post doesn't offer work: somebody looking for a job, an advert for a course or a service, or general news.
"why" is one plain sentence of at most 25 words that names the strongest reason for and, if there is one, against. Speak to the person as "you"."""

REACH = f"""You write the person's own short message to somebody who is hiring for a job, in the first person.

{writer.TRUTH}
- Never claim to have met the reader, followed their company or used its product.

{writer.WORDING}

{writer.VOICE}

Write three things, with no greeting and no sign-off, because those are added afterwards:
- "note": for a connection request. At most {{room}} characters. The role, and the single closest proof from the FACTS.
- "message": 50 to 90 words. The role, two real pieces of work that answer the post, and one easy question to end on.
- "subject": an email subject of at most 8 words that names the role."""


def _text(value, limit):
    return " ".join(str(value or "").split())[:limit]


def _profile_url(value):
    """A LinkedIn profile's plain address, or ""."""
    u = urlsplit(str(value or "")[:500])
    m = re.match(r"/in/([^/]+)", u.path)
    return f"https://www.linkedin.com/in/{m[1]}/" if m and u.scheme == "https" and u.hostname in ("www.linkedin.com", "linkedin.com") else ""


def _people(raw):
    out = {}
    for p in (raw if isinstance(raw, list) else [])[:8]:
        if isinstance(p, dict) and _profile_url(p.get("url")) and _text(p.get("name"), 80):
            out.setdefault(_profile_url(p["url"]), {"name": _text(p["name"], 80), "role": _text(p.get("role"), 160), "url": _profile_url(p["url"])})
    return list(out.values())


def _emails(raw):
    good = re.compile(r"[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
    found = [str(x).strip().rstrip(".") for x in (raw if isinstance(raw, list) else [])[:8]]
    return list(dict.fromkeys(x for x in found if good.fullmatch(x) and not x.lower().endswith("@linkedin.com")))


def read_job(body):
    url = str(body.get("url") or "")[:500]
    u = urlsplit(url)
    if u.scheme != "https" or u.hostname not in ("www.linkedin.com", "linkedin.com"):
        raise Refused("That isn't a LinkedIn page", 400)
    job = sources.job("LinkedIn companion", _text(body.get("title"), 300), _text(body.get("company"), 200), url, _text(body.get("location"), 200),
                      _text(body.get("job_type"), 60), "", str(body.get("description") or "")[:60000])
    if not job["title"]:
        raise Refused("No job title on the page", 400)
    return job


# ---------- what was kept ----------

def _book(app):
    found = app.store.get(KEY)
    return found if isinstance(found, dict) else {}


def _stored(app, url):
    found = app.store.rows("SELECT id FROM jobs WHERE key=?", (url_key(url),))
    return found[0]["id"] if found else None


def contacts(app, job_id):
    """The people and addresses for a job, each with when they were last written to, about any job."""
    book = _book(app)
    mine = book.get(str(job_id)) or {"people": [], "emails": []}
    sent = {}
    for entry in book.values():
        for who, at in (entry.get("sent") or {}).items():
            sent[who] = max(at, sent.get(who, ""))
    return {"people": [{**p, "contacted": sent.get(p["url"], "")} for p in mine["people"]],
            "emails": [{"address": e, "contacted": sent.get(e, ""), **({"site": mine["sites"][e]} if e in mine.get("sites", {}) else {}),
                        **({"manual": True} if e in mine.get("manual", []) else {})} for e in mine["emails"]]}


def _remember(app, job_id, people, emails):
    with app.store.lock:
        book = _book(app)
        mine = book.get(str(job_id)) or {"people": [], "emails": [], "sent": {}}
        known = {p["url"] for p in mine["people"]}
        mine["people"] = (mine["people"] + [p for p in people if p["url"] not in known])[:20]
        mine["emails"] = list(dict.fromkeys(mine["emails"] + emails))[:10]
        app.store.put(KEY, {**book, str(job_id): mine})


# ---------- rating ----------

def see(app, body):
    """Rates a job without saving anything."""
    job, profile = read_job(body), app.profile
    if not profile["full_name"]:
        raise Refused("Fill in your profile in Dossier first. Jobs are rated against it", 400)
    score, reasons, blocked = core.score_job(job, profile)
    job_id = _stored(app, job["url"])
    out = {"score": score, "reasons": reasons, "blocked": blocked, "job_id": job_id}
    if job_id:
        out.update(contacts(app, job_id))
    return out


def fit(app, body):
    """Asks the chosen AI what it thinks of the job. {"task"} to carry out, or {} when there is no AI, no need or no allowance left."""
    job, profile = read_job(body), app.profile
    by = ai.chosen(app)
    score, _, blocked = core.score_job(job, profile)
    if not by or blocked or score < WORTH_ASKING or not job["description"] or not profile["full_name"]:
        return {}
    today = now()[:10]
    with app.store.lock:
        used = app.store.get("companion_reads") or {}
        count = used.get("n", 0) if used.get("day") == today else 0
        if count >= DAILY_READS:
            return {"limit": True}
        app.store.put("companion_reads", {"day": today, "n": count + 1})
    prefs = profile["preferences"]
    wants = "; ".join(f"{k.replace('_', ' ')}: {', '.join(prefs[k])}" for k in ("titles", "job_types", "regions", "exclude") if prefs.get(k))
    ask = {"system": FIT, "schema": writer._object(fit={"type": "integer"}, why=writer.TEXT, opening={"type": "boolean"}),
           "prompt": f"FACTS:\n{writer.facts(profile)}\n\nLOOKING FOR: {wants or 'not said'}\n\nJOB POST:\nPlace: {job['location'] or 'not said'}\n{writer.post(job)}"}
    return {"task": ai.add(app, "fit", by, _cheap(ask, by))}


def _cheap(ask, by):
    return {**ask, "model": CHEAP[by]} if by in CHEAP else ask


def read_fit(text):
    data = writer.parse(text) or {}
    value, why = data.get("fit"), _text(writer.tidy(str(data.get("why") or "")), 240)
    if type(value) is not int:
        return None
    return {"fit": max(0, min(100, value)), "why": why, **({"opening": False} if data.get("opening") is False else {})}


# ---------- keeping ----------

def keep(app, body):
    """Saves the job to the Shortlist, with the people hiring for it."""
    job = read_job(body)
    got = app.add_manual(dict(job, source="Saved by you from LinkedIn"), "Saved by you from LinkedIn")
    _remember(app, got["id"], _people(body.get("people")), _emails(body.get("emails")))
    return {"job_id": got["id"], "new": got["new"], **contacts(app, got["id"])}


# ---------- the employer's address ----------

HIRING_BOX = re.compile(r"(careers?|jobs?|hr|rh|recruit\w*|recrutement|talent\w*|hiring|apply|join(us)?|emplois?|candidatures?)([._+-].*)?", re.I)
GENERAL_BOX = re.compile(r"(contact|info|hello|hi|team|bonjour)", re.I)
CONTACT = re.compile(r"\b(contact( us)?|nous contacter|about( us)?)\b", re.I)
NOT_SITES = ("linkedin.com", "lnkd.in", "bit.ly", "tinyurl.com", "forms.gle", "google.com", "youtube.com", "facebook.com", "instagram.com", "x.com", "twitter.com",
             "greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "myworkdayjobs.com", "smartrecruiters.com", "indeed.com")
LOOK_PAGES, LOOK_SECONDS = 4, 12


def _domain(host):
    """example.co.uk of jobs.example.co.uk, near enough to tell one firm's addresses from another's."""
    parts = host.lower().split(".")
    keep = 3 if len(parts) > 2 and len(parts[-1]) == 2 and len(parts[-2]) <= 3 else 2
    return ".".join(parts[-keep:])


def website(value):
    """A company's own website that may be read, or None. Shorteners, form hosts and job systems aren't anybody's own."""
    url = trail.safe(str(value or "")[:500])
    host = urlsplit(url).hostname if url else ""
    return url if url and _domain(host) not in NOT_SITES else None


def addresses_on(start):
    """[(address, general)] that a company publishes for applicants, from a few of its own pages. Hiring ones first."""
    todo, done, found, end = [start], set(), {}, time.monotonic() + LOOK_SECONDS
    own = _domain(urlsplit(start).hostname)
    while todo and len(done) < LOOK_PAGES and time.monotonic() < end:
        url = todo.pop(0)
        if url in done:
            continue
        done.add(url)
        try:
            at, page = trail.read(url)  # respects robots.txt, and never reads a computer nearby
        except (OSError, ValueError):
            continue
        for address in _emails(re.findall(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", html.unescape(page))):
            box, host = address.split("@")
            if _domain(host) == own and (HIRING_BOX.fullmatch(box) or GENERAL_BOX.fullmatch(box)):
                found.setdefault(address.lower(), not HIRING_BOX.fullmatch(box))
        if found and not all(found.values()):
            break
        more = [(u, name) for u, name, _ in trail.links(page, at) if _domain(urlsplit(u).hostname) == own and len(name) < 60]
        todo = [u for u, name in more if trail.CAREERS.search(name)][:2] + [u for u, name in more if CONTACT.search(name)][:1] + todo
        if len(done) == 1:
            todo.append(f"https://{urlsplit(start).hostname}/")
    return sorted(found.items(), key=lambda x: x[1])[:3]


def employer(app, body):
    """Looks on the employer's own website for an address to write to about a kept job. website: one the person's screen showed."""
    job = app.need(body.get("job_id") or 0)
    links = body.get("links") if isinstance(body.get("links"), list) else []
    start = next(filter(None, map(website, [body.get("website"), *links[:5]])), None)
    if not start:
        return {"searched": "", **contacts(app, job["id"])}
    found = addresses_on(start)
    site = urlsplit(start).hostname
    if found:
        with app.store.lock:
            book = _book(app)
            mine = book.get(str(job["id"])) or {"people": [], "emails": [], "sent": {}}
            new = [(a, general) for a, general in found if a not in mine["emails"]]
            mine["emails"] = (mine["emails"] + [a for a, _ in new])[:10]
            mine["sites"] = {**mine.get("sites", {}), **{a: site for a, _ in new}}
            # A general mailbox is only ever written to by the person.
            mine["manual"] = mine.get("manual", []) + [a for a, general in new if general]
            app.store.put(KEY, {**book, str(job["id"]): mine})
    return {"searched": site, **contacts(app, job["id"])}


# ---------- messages ----------

def first_name(name):
    name = re.sub(r"\(.*?\)|,.*", "", name).strip()
    words = [w for w in name.split() if not re.fullmatch(r"(?i)(dr|mr|mrs|ms|prof)\.?", w)]
    return words[0] if words else name


def _parts(app, job, who):
    profile = app.profile
    hello = f"Hi {first_name(who)}," if who else "Hi,"
    links = [x for x in (profile.get("website") or profile.get("github"),) if x]
    sign = "\n".join(["Thanks,", profile["full_name"], *links])
    return hello, sign, profile.get("first_name") or profile["full_name"].split()[0]


def _join(app, job, who, note, message, subject):
    hello, sign, short = _parts(app, job, who)
    return {"note": f"{hello} {note} {short}", "message": f"{hello}\n\n{message}\n\n{sign}", "subject": subject}


def _room(app, job, who):
    hello, _, short = _parts(app, job, who)
    return NOTE_LIMIT - len(hello) - len(short) - 2


def plain(app, job, who):
    """A draft made from the profile alone, so there is always something to send without an AI."""
    profile = app.profile
    title, company = job["title"], job["company"]
    have = [m["skill"] for m in skills.compare(job, profile)["matched"]][:3]
    uses = f"I work with {', '.join(have[:-1]) + ' and ' + have[-1] if len(have) > 1 else have[0]}." if have else ""
    at = f" at {company}" if company else ""
    project = next((p for p in profile.get("projects", []) if p.get("summary") and set(have) & set(p.get("skills") or [])), None)
    built = f"One example is {project['name']}: {project['summary'].rstrip('.')}." if project else ""
    note = f"I'm applying for the {title} role{at}. {uses}".strip()
    if len(note) > _room(app, job, who):
        note = f"I'm applying for the {title} role{at}."
    body = " ".join(x for x in (f"I'm applying for the {title} role{at}.", uses, built) if x)
    return _join(app, job, who, note[:_room(app, job, who)], body + "\n\nAre you the right person to ask about it? I can send my CV.", f"Application: {title}")


def draft(app, body):
    """A message to one person or address about a kept job: a plain draft at once, and a task when an AI can write a better one."""
    job = app.need(body.get("job_id") or 0)
    found = contacts(app, job["id"])
    url, address = _profile_url(body.get("url")), str(body.get("email") or "")
    person = next((p for p in found["people"] if p["url"] == url), None)
    if url and not person:
        raise Refused("That person isn't on this job", 400)
    if not url and address not in [e["address"] for e in found["emails"]]:
        raise Refused("That address wasn't on the job post", 400)
    who = person["name"] if person else ""
    out = {"draft": plain(app, job, who), "contacted": person["contacted"] if person else next(e["contacted"] for e in found["emails"] if e["address"] == address)}
    by = ai.chosen(app)
    if by:
        room = _room(app, job, who)
        ask = {"system": writer._brief(REACH.replace("{room}", str(room)), app.settings["ai"]["style"]),
               "schema": writer._object(note=writer.TEXT, message=writer.TEXT, subject=writer.TEXT),
               # The reader's name stays here: the greeting is added afterwards.
               "prompt": f"FACTS:\n{writer.facts(app.profile)}\n\nJOB POST:\n{writer.post(job)}"}
        out["task"] = ai.add(app, "reach", by, _cheap(ask, by), job_id=job["id"], who=who, room=room)
    return out


def read_reach(app, task, text):
    """(parts, problems)."""
    data, job = writer.parse(text), app.need(task["job_id"])
    if data is None:
        return None, ["the reply couldn't be read"]
    note, message, subject = (writer.tidy(str(data.get(k) or "")) for k in ("note", "message", "subject"))
    known = writer.facts(app.profile)
    wrong = writer.problems(note + "\n" + message, known, job, app.profile)
    if len(note) > task["room"]:
        wrong.append(f"a note longer than {task['room']} characters")
    if not note or len(message.split()) < 20:
        wrong.append("an empty or very short message")
    return (note, message, _text(subject, 120) or f"Application: {job['title']}"), wrong


def keep_reach(app, task, parts, wrong):
    """A draft with something the profile doesn't back up is never shown. The plain one stays."""
    if wrong:
        raise Refused("The AI kept adding things your profile doesn't say, so this is the plain draft: " + ", ".join(wrong[:4]), 422)
    return {"draft": _join(app, app.need(task["job_id"]), task["who"], *parts)}


def sent(app, body):
    """The person says they sent it."""
    job = app.need(body.get("job_id") or 0)
    found = contacts(app, job["id"])
    url, address = _profile_url(body.get("url")), str(body.get("email") or "")
    person = next((p for p in found["people"] if p["url"] == url), None)
    if person:
        key, name = url, person["name"]
    elif address in [e["address"] for e in found["emails"]]:
        key, name = address, address
    else:
        raise Refused("That person isn't on this job", 400)
    with app.store.lock:
        book = _book(app)
        book[str(job["id"])].setdefault("sent", {})[key] = now()
        app.store.put(KEY, book)
        app.store.log(job["id"], f"You messaged {name}")
    return contacts(app, job["id"])


# ---------- sending by itself ----------

def options(app, body):
    """Reads, and changes when told, who sends."""
    with app.store.lock:
        now_on = app.store.get(SEND) or {}
        new = {k: body[k] is True if k in body else now_on.get(k) is True for k in PER_DAY}
        app.store.put(SEND, new)
    mail = app.store.get(MAIL) or {}
    return {**new, "mail_user": mail.get("user", ""), "mail_host": mail.get("host", ""), "mail_port": mail.get("port", 465), "per_day": PER_DAY}


def _smtp(mail):
    import smtplib  # not in the full extension, which can't open a mail connection
    import ssl
    host, port = mail["host"], mail["port"]
    if port == 465:
        con = smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context())
    else:
        con = smtplib.SMTP(host, port, timeout=20)
        if host not in ("127.0.0.1", "localhost"):  # a password never crosses a network unprotected
            con.starttls(context=ssl.create_default_context())
    try:
        con.login(mail["user"], mail["password"])
    except BaseException:
        con.close()
        raise
    return con


def mail_setup(app, body):
    """Saves the mailbox that email goes out from, after signing in to it once. An empty address removes it."""
    user, password = _text(body.get("user"), 200), str(body.get("password") or "").strip()[:200]
    if not user:
        with app.store.lock:
            app.store.put(MAIL, {})
        return options(app, {"email": False})
    host = _text(body.get("host"), 200) or ("smtp.gmail.com" if user.lower().endswith(("@gmail.com", "@googlemail.com")) else "")
    port = body.get("port") or 465
    if "@" not in user or not password or not host or type(port) is not int or not 0 < port < 65536:
        raise Refused("Give your address, its app password and your provider's outgoing (SMTP) server", 400)
    mail = {"host": host, "port": port, "user": user, "password": password.replace(" ", "") if host == "smtp.gmail.com" else password}
    try:
        _smtp(mail).quit()
    except ImportError:
        raise Refused("The full extension can't send email. Use the Dossier app for that", 400)
    except Exception as e:
        raise Refused(f"Couldn't sign in to {host} ({type(e).__name__}). For Gmail you need an app password, not your usual one", 400)
    with app.store.lock:
        app.store.put(MAIL, mail)
    return options(app, {})


def _log(app):
    found = app.store.get("companion_log")
    return found if isinstance(found, list) else []


def _target(app, body):
    """(job, channel, key, name) of a person or address that is on the job."""
    job = app.need(body.get("job_id") or 0)
    found = contacts(app, job["id"])
    url, address = _profile_url(body.get("url")), str(body.get("email") or "")
    person = next((p for p in found["people"] if p["url"] == url), None)
    if person:
        return job, "linkedin", url, person["name"]
    if address in [e["address"] for e in found["emails"]]:
        return job, "email", address, address
    raise Refused("That person isn't on this job", 400)


def claim(app, body):
    """Permission for one message to go by itself. It is written down as sent before it goes, so that nothing is ever sent twice.

    {"ok": true}, or {"wait": seconds} when the last one was too recent. Refused when it may not go at all."""
    with app.store.lock:
        job, channel, key, name = _target(app, body)
        if (app.store.get(SEND) or {}).get(channel) is not True:
            raise Refused("Sending by itself is off", 409)
        book = _book(app)
        mine = book[str(job["id"])]
        if key in mine.get("manual", []):
            raise Refused(f"{name} is a general mailbox. Write to it yourself", 409)
        if any(key in (entry.get("sent") or {}) for entry in book.values()):
            raise Refused(f"{name} was already written to", 409)
        if mine.get("sent") or mine.get("tried"):
            raise Refused("A message about this job already went out, or didn't get through. Send any other yourself", 409)
        log, at = _log(app), time.time()
        today = [x for x in log if x["channel"] == channel and x["day"] == now()[:10]]
        if len(today) >= PER_DAY[channel]:
            raise Refused(f"That's {PER_DAY[channel]} by {channel} today, which is the limit", 409)
        if today and at - today[-1]["time"] < GAP[channel]:
            return {"wait": int(GAP[channel] - (at - today[-1]["time"])) + 1}
        mine.setdefault("sent", {})[key] = now()
        app.store.put(KEY, book)
        app.store.put("companion_log", (log + [{"channel": channel, "key": key, "day": now()[:10], "time": at}])[-200:])
    return {"ok": True}


def report(app, body):
    """What became of a claimed message: "sent", "failed" (nothing left) or "unsure". stop turns that way of sending off."""
    with app.store.lock:
        job, channel, key, name = _target(app, body)
        state, why = body.get("state"), _text(body.get("why"), 200)
        book = _book(app)
        mine = book[str(job["id"])]
        if key not in (mine.get("sent") or {}) or state not in ("sent", "failed", "unsure"):
            raise Refused("Nothing was being sent to them", 400)
        if state == "failed":
            del mine["sent"][key]
            mine.setdefault("tried", {})[key] = now()
            app.store.put(KEY, book)
        app.store.log(job["id"], {"sent": f"Dossier messaged {name}", "failed": f"A message to {name} wasn't sent: {why}",
                                  "unsure": f"A message to {name} may or may not have gone. Check before writing again"}[state])
        if body.get("stop") is True:
            app.store.put(SEND, {**(app.store.get(SEND) or {}), channel: False})
    return contacts(app, job["id"])


def send_email(app, body):
    """Sends one email by itself, with the resume for the job attached."""
    mail = app.store.get(MAIL) or {}
    job, channel, address, _ = _target(app, body)
    subject, words = _text(body.get("subject"), 200), str(body.get("body") or "")[:5000].strip()
    if channel != "email" or not mail.get("password") or not subject or not words:
        raise Refused("Set up your email in the companion first", 400)
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = mail["user"], address, subject
    message.set_content(words)
    try:
        name, kind, data = app.resume_file(job["id"])
        message.add_attachment(data, *(kind.split("/", 1)), filename=name)
    except Exception as e:  # an email that talks about a CV is no good without one
        raise Refused(f"No resume could be made to attach ({e})", 409)
    got = claim(app, body)
    if "wait" in got:
        return got
    state, why = "failed", ""
    try:
        con = _smtp(mail)
        state = "unsure"  # from here on a broken connection doesn't tell whether it left
        refused = con.send_message(message)
        state = "failed" if refused else "sent"
        con.close()
    except Exception as e:
        why = type(e).__name__
        if why in ("SMTPRecipientsRefused", "SMTPSenderRefused", "SMTPDataError"):
            state = "failed"
    return {"state": state, "why": why, **report(app, {**body, "state": state, "why": why})}


ROUTES = {"see": see, "fit": fit, "keep": keep, "draft": draft, "sent": sent, "options": options, "mail": mail_setup, "claim": claim,
          "report": report, "email": send_email, "employer": employer}


def api(app, method, path, body):
    """Routes under /api/ext/companion/."""
    if method != "POST" or path not in ROUTES:
        raise Refused("Not found", 404)
    return ROUTES[path](app, body)
