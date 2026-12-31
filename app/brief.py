"""What a job post says, in a few lines: for the list of jobs and for the Summary of one. Only the post's own words, never new ones."""
import json
import re

from . import core, skills

MONEY = r"(?:(?:US|CA|AU|C|A)?\$|€|£|\b(?:USD|EUR|GBP|CAD|AUD|CHF|DZD) ?)"
AFTER = r"(?: ?(?:USD|EUR|GBP|CAD|AUD|CHF|DZD|euros?|dollars?|pounds?)\b)"
NUMBER = r"\d{1,3}(?:[,. ]\d{3})+(?:\.\d\d)?|\d+(?:\.\d+)?"
PERIOD = r"(?: ?(?:gross|net|before tax))?,? ?(?:(?:per|an?|/) ?(?:hour|hr|day|week|month|year|annum|project|word)\b|(?:hourly|daily|weekly|monthly|yearly|annually)\b)"
SPAN = rf"(?:{NUMBER}) ?[kK]?\b(?:{AFTER})?(?: ?(?:-|–|—|to|and) ?{MONEY}?(?:{NUMBER}) ?[kK]?\b)?"
AMOUNT = re.compile(rf"(?:{MONEY}{SPAN}(?:{AFTER})?|{SPAN}{AFTER})(?P<period>{PERIOD})?", re.I)
ABOUT_PAY = re.compile(r"\b(salary|pay|paid|compensation|wage|stipend|rate|earn|remuneration|OTE)\b", re.I)
NOT_PAY = re.compile(r"\b(budget|allowance|raised|funding|revenue|credit|bonus|reimburs\w*|contribution|valuation|up to \d+% |stock|referral|customers|turnover|worth of)\b", re.I)
BULLET = re.compile(r"^(?:[-*•·▪◦‣●–]|\d{1,2}[.)])\s+")
MOST = 4


def pay(text):
    """The pay as the post writes it, or "". Money for anything else, such as a course budget, isn't pay."""
    for piece in re.split(r"\n|(?<=[a-z).])[.;] ", str(text or "")):
        if NOT_PAY.search(piece):
            continue
        for m in AMOUNT.finditer(piece):
            digits = [int(re.sub(r"\D", "", re.sub(r"\.\d\d?\b(?!\d)", "", n)) or 0) for n in re.findall(NUMBER, m[0])]
            if (m["period"] or ABOUT_PAY.search(piece)) and max(digits, default=0) >= 5 and not re.match(r" ?(?:m|mn|bn|million|billion|%)\b", piece[m.end():], re.I):
                return " ".join(m[0].split()).strip(" ,.")
    return ""


def _short(line, limit):
    """One sentence, ended at a word when it is too long."""
    line = " ".join(BULLET.sub("", line).split())
    first = re.match(r".{25,}?[.!?](?=\s|$)", line)
    line = first[0] if first else line
    if len(line) > limit:
        line = line[:limit].rsplit(" ", 1)[0].rstrip(" ,;:(-") + "…"
    if line.split(" ", 1)[0].islower():
        line = line[0].upper() + line[1:]
    return line.rstrip(".")


def points(description, *kinds, limit=200):
    """The first few things the post says under headings of these kinds (see skills.sections)."""
    out = []
    for kind, body in skills.sections(description):
        if kind in kinds:
            for line in body.split("\n"):
                if 20 <= len(line.strip()) and not line.strip().endswith(":") and line.count(" | ") < 2:
                    out.append(_short(line, limit))
    return list(dict.fromkeys(out))[:MOST]


def gist(description):
    """The one line that tells this job from the next: what the person would do."""
    found = points(description, "duties", limit=150) or points(description, "other", limit=150)
    return found[0] if found else ""


def row(job):
    """What the list shows, kept with the job so that a long list needn't read every post."""
    text = job.get("description") or ""
    return json.dumps({"pay": pay(text), "gist": gist(text)}, ensure_ascii=False)


def summary(job):
    text = job.get("description") or ""
    return {"pay": pay(text), "years": core.needed_years(text), "duties": points(text, "duties") or points(text, "other")[:2], "needs": points(text, "required")}
