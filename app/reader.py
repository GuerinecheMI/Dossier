"""Reading public feeds politely, and the shape every job takes. Used by every source."""
import queue
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from .core import to_text

MAX_BYTES = 40_000_000
AGENT = "Mozilla/5.0 (compatible; Dossier/1.0; personal local job reader)"


GAP = 0.5  # seconds between two requests to the same site
_turns, _turns_lock = {}, threading.Lock()


def _read(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/json, application/xml, */*"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(MAX_BYTES).decode("utf-8", "replace")


def get(url):
    """Reads one address. Sources run side by side, but each site gets one request at a time, unhurried."""
    if not url.startswith("https://"):
        raise ValueError("Only https addresses are read")
    with _turns_lock:
        turn = _turns.setdefault(urllib.parse.urlsplit(url).netloc.lower(), {"lock": threading.Lock(), "next": 0.0})
    with turn["lock"]:
        wait = turn["next"] - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return _read(url)
        finally:
            turn["next"] = time.monotonic() + GAP


class Found(list):
    """Jobs, plus a note when part of a source didn't answer."""
    note = ""


def read_all(plan, workers=8):
    """Runs (name, read) pairs side by side and yields (name, jobs, error) as each one finishes."""
    todo, done = queue.Queue(), queue.Queue()
    for item in plan:
        todo.put(item)

    def work():
        while True:
            try:
                name, read = todo.get_nowait()
            except queue.Empty:
                return
            try:
                done.put((name, read(), ""))
            except Exception as e:  # one broken source must not stop the others
                done.put((name, [], f"{type(e).__name__}: {e}"[:200]))
    for _ in range(min(workers, len(plan))):
        threading.Thread(target=work, daemon=True).start()  # daemon, so closing Dossier never waits for a slow site
    for _ in plan:
        yield done.get()


def day(value):
    """Any feed date to YYYY-MM-DD, or an empty string."""
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, timezone.utc).strftime("%Y-%m-%d")
        if re.match(r"\d{4}-\d\d-\d\d", value or ""):
            return value[:10]
        return parsedate_to_datetime(value).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def names(items):
    return [i if isinstance(i, str) else str(i.get("name", "")) for i in (items or [])]


# Some careers pages name a city and no country.
ALGERIAN_CITY = re.compile(r"\b(Algiers|Alger|Oran|Annaba|Tlemcen|B[ée]ja[ïi]a|S[ée]tif|Blida|Ouargla|Tizi Ouzou)\b", re.I)


def job(source, title, company, url, location="", job_type="", posted="", description="", location_full="", logo=""):
    location_full = location_full or to_text(location)
    if ALGERIAN_CITY.search(location_full) and "algeria" not in location_full.lower():
        location_full += ", Algeria"
    return dict(source=source, title=to_text(title), company=to_text(company), url=(url or "").strip(),
                location=to_text(location), location_full=location_full,
                job_type=job_type or "", posted=day(posted), description=to_text(description),
                logo=logo if str(logo).startswith("https://") else "")


REMOTE = re.compile(r"\b(remote|anywhere|worldwide|global|home[- ]based|work from home)\b", re.I)


def remote(place):
    """Says “Remote” in front of a place that a page marks as remote somewhere else."""
    return place if REMOTE.search(place or "") else f"Remote, {place}" if place else "Remote"


BARE_AMP = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")


def read_xml(raw):
    """Refuses document types and entities, and repairs the bare “&” some feeds put in addresses."""
    if "<!DOCTYPE" in raw[:2000].upper() or "<!ENTITY" in raw.upper():
        raise ValueError("Unexpected document type in feed")
    parts = re.split(r"(<!\[CDATA\[.*?\]\]>)", raw, flags=re.S)
    parts[::2] = [BARE_AMP.sub("&amp;", p) for p in parts[::2]]
    return ET.fromstring("".join(parts).lstrip("\ufeff \r\n"))


def places(items):
    """(short text, full text) for a list of places."""
    where = list(dict.fromkeys(x.strip() for x in items if x and x.strip()))
    return ", ".join(where[:4]) + (f" and {len(where) - 4} more" if len(where) > 4 else ""), ", ".join(where)


def gather(requests, days=0):
    """Runs (address, parser) pairs one after another, without repeats. With `days`, leaves out older jobs."""
    jobs, seen, failed, problem = Found(), set(), 0, None
    cut = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d") if days else ""
    for url, parse in requests:
        try:
            batch = parse(get(url))
        except Exception as e:
            failed, problem = failed + 1, e
            continue
        for j in batch:
            if j["url"] not in seen and (not j["posted"] or j["posted"] >= cut):
                seen.add(j["url"])
                jobs.append(j)
    if problem and failed == len(requests):
        raise problem
    if failed:
        jobs.note = f"{failed} of {len(requests)} pages didn't answer"
    return jobs
