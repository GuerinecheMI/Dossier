"""What a post says about pay and working hours: the pay by the hour, and the time zones the team works in.

Read from the post's own words. When it says nothing clear, this says nothing: a wrong wage or a wrong hour is worse than none. The clock itself
is left to the interface, because the browser knows every time zone and Python on Windows doesn't. Plain functions, no network, no database.
"""
import re

from . import core, facts

# ---------- pay ----------

SIGNS = {"$": "USD", "US$": "USD", "CA$": "CAD", "C$": "CAD", "AU$": "AUD", "A$": "AUD", "NZ$": "NZD", "S$": "SGD", "€": "EUR", "£": "GBP", "₹": "INR", "EURO": "EUR", "EUROS": "EUR", "DOLLARS": "USD", "DOLLAR": "USD", "POUNDS": "GBP"}
CODES = "USD EUR GBP CAD AUD NZD SGD CHF PLN INR DZD AED SEK NOK DKK CZK RON ZAR BRL".split()
_CUR = r"(?:(?:US|CA|AU|NZ|C|A|S)?\$|[€£₹]|\b(?:" + "|".join(CODES) + r")\b)"
_NUM = r"\d{1,3}(?:[,. \u00a0\u202f]\d{3})+(?:\.\d{1,2})?(?!\d)|\d+(?:[.,]\d{1,2})?(?!\d)"
_AFTER = r"(?:\b(?:" + "|".join(CODES) + r"|euros?|dollars?|pounds)\b|[€£])"
MONEY = re.compile(rf"(?P<c1>{_CUR})? ?(?P<a>{_NUM}) ?(?P<ka>[kK]\b)?(?: ?(?P<c2>{_AFTER}))?"
                   rf"(?: ?(?:-|–|—|\bto\b|\band\b) ?(?P<c3>{_CUR})? ?(?P<b>{_NUM}) ?(?P<kb>[kK]\b)?(?: ?(?P<c4>{_AFTER}))?)?(?P<big> ?(?:[mMbB]\b|million|billion|bn\b|%|\+? ?(?:employees|people|customers)))?", re.I)
UNIT = {"hour": r"hour|hr|h\b|hourly", "day": r"day|daily", "week": r"week|weekly", "month": r"month|mo\b|monthly|mth", "year": r"year|yr|annum|annual|annually|yearly|p\.?a\.?\b"}
AFTER = re.compile(r"^[^\w/]{0,3}(?:\(?(?:gross|net|usd|eur|gbp|cad|base|brut)\)? ?)?(?:/|\ban?\b|\bper\b|\beach\b)? ?(?:(?P<hour>" + UNIT["hour"] + ")|(?P<day>" + UNIT["day"] + ")|(?P<week>" + UNIT["week"] + ")|(?P<month>" + UNIT["month"] + ")|(?P<year>" + UNIT["year"] + r"))(?![a-z])", re.I)
BEFORE = re.compile(r"\b(?:(?P<hour>hourly|per hour)|(?P<day>daily|day) rate|(?P<month>monthly)|(?P<year>annual|yearly|annually|per year|per annum))\b", re.I)
CUE = re.compile(r"\b(salary|salaries|pay|paid|pays|wage|wages|compensation|base|remuneration|rate|rates|range|earn|ote|salaire|gehalt)\b", re.I)
OTHER = re.compile(r"\b(rais\w+|funding|funded|revenue|arr|valuation|valued|series [a-e]|stipend|allowance|budget|reimburs\w*|401|bonus of|sign[- ]on|signing|referral|credits?|voucher|grant|fee|fees|fine|worth|"
                   r"per user|per seat|a user|subscription|customers? pay|up to .{0,12}(?:courses?|equipment)|for (?:courses?|equipment|your (?:home )?office|learning|training|internet|phone|travel|wellness|gym)|internet|phone|travel|wellness|gym|lifestyle|co-?working)\b", re.I)
WEEK = re.compile(r"\b(\d{1,2})(?: ?(?:-|–|to) ?(\d{1,2}))? ?(?:hours|hrs|h)(?: ?(?:a|per|each|/) ?|/)week\b", re.I)
LIKELY = {"hour": (1, 1000), "day": (10, 5000), "week": (50, 20000), "month": (100, 60000), "year": (3000, 2000000)}


def _number(text, k):
    text = re.sub(r"[ \u00a0\u202f]", "", text)
    text = re.sub(r"[,.](?=\d{3}(?:\D|$))", "", text).replace(",", ".")
    return float(text) * (1000 if k else 1)


def _currency(*found):
    for x in found:
        if x:
            return SIGNS.get(x.upper()) or (x.upper() if x.upper() in CODES else None)
    return None


def _name(match):
    return next((k for k, v in match.groupdict().items() if v), None) if match else None


def hours_a_week(text):
    """The hours a week the post gives, as (fewest, most), or None."""
    m = WEEK.search(text)
    if not m or not 4 <= int(m[1]) <= 60:
        return None
    return int(m[1]), max(int(m[1]), int(m[2] or m[1]))


def pay(job):
    """{"low", "high", "currency", "period", "hour": [low, high], "week", "quote"} or None."""
    text = str(job.get("description") or "")[:60000]
    if not re.search(r"\d", text):
        return None
    found, asked = [], hours_a_week(text)
    above = ""
    for line in core._pieces(text):
        head, above = above, line[-80:]
        for m in MONEY.finditer(line):
            currency = _currency(m["c1"], m["c2"], m["c3"], m["c4"])
            if not currency or m["big"]:
                continue
            before, after = line[max(0, m.start() - 60):m.start()], line[m.end():m.end() + 40]
            cue = CUE.search(before) or CUE.search(after[:25]) or CUE.search(line[:40])
            alone = bool(m["b"]) and len(line.strip()) - (m.end() - m.start()) < 12  # a line that is only a range, under a heading or not
            if alone and not OTHER.search(head):
                cue = cue or CUE.search(head) or CUE.search("range")
            if OTHER.search(before[-45:]) or OTHER.search(after) and not CUE.search(before):
                continue
            low = _number(m["a"], m["ka"] or m["kb"] and float(re.sub(r"\D", "", m["a"]) or 0) < 1000)
            high = _number(m["b"], m["kb"] or m["ka"]) if m["b"] else low
            period = _name(AFTER.match(after)) or _name(BEFORE.search(before)) or ("year" if cue and low >= 12000 else None)
            if not period or not (cue or period in ("hour", "day", "year")) or low > high or high > low * 5:
                continue
            if not all(LIKELY[period][0] <= x <= LIKELY[period][1] for x in (low, high)):
                continue
            found.append((bool(cue), bool(m["b"]), {"low": low, "high": high, "currency": currency, "period": period, "quote": line.strip(" -•*")[:220]}, line))
    if not found:
        return None
    _, _, best, line = max(found, key=lambda x: x[:2])  # max keeps the first of equals
    if best["period"] in ("hour", "day", "year"):  # yearly pay is nearly always given for a full week, also for part-time work
        asked = None
    elif not asked:
        named = re.search(r"\bfor (\d{1,2}) (?:hours|hrs)\b", line)
        asked = (int(named[1]),) * 2 if named and 4 <= int(named[1]) <= 60 else None
    week = sum(asked) / 2 if asked else 40
    by = {"hour": 1, "day": 8, "week": week, "month": week * 52 / 12, "year": week * 52}[best["period"]]
    return {**best, "hour": [round(best["low"] / by, 2), round(best["high"] / by, 2)], "week": week, "week_said": bool(asked)}


# ---------- hours ----------

EAST, CENTRAL, MOUNTAIN, PACIFIC = "America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"
ZONES = [(re.compile(p), z) for p, z in (  # what a post writes, with its capitals, and the places that stand for it
    (r"\b(?:EST|EDT|ET|Eastern(?= (?:or|and) (?:Central|Pacific|Mountain)\b)|Eastern(?: Standard| Daylight)?(?: Time| time| hours| zone)|US East(?:ern)?(?: Coast| coast)?|East Coast)\b", [("US Eastern", EAST)]),
    (r"\b(?:CDT|Central(?= (?:or|and) (?:Eastern|Pacific|Mountain)\b)|(?:US )?Central(?: Standard| Daylight)? (?:Time|time|zone)(?! ?\(?CET))\b", [("US Central", CENTRAL)]),
    (r"\b(?:MST|MDT|Mountain(?: Standard| Daylight)? (?:Time|time))\b", [("US Mountain", MOUNTAIN)]),
    (r"\b(?:PST|PDT|PT|Pacific(?: Standard| Daylight)?(?: Time| time| hours| zone)|US West(?:ern)?(?: Coast| coast)?|West Coast)\b", [("US Pacific", PACIFIC)]),
    (r"\b(?:CET|CEST|Central European(?: Summer)? [Tt]ime|(?:European|Europe|EU)(?:an)?(?:'s)? (?:time ?zones?|working hours|business hours|hours|time))\b", [("Central Europe", "Europe/Paris")]),
    (r"\b(?:EET|EEST|Eastern European [Tt]ime)\b", [("Eastern Europe", "Europe/Athens")]),
    (r"\b(?:BST|UK (?:time ?zone|time|hours|working hours|business hours)|London time|WET)\b", [("UK", "Europe/London")]),
    (r"\b(?:(?:US|U\.S\.) and (?:EU|European)\b|(?:US|U\.S\.|USA|American|North American?) (?:time ?zones?|hours|business hours|working hours|time))\b", [("US Eastern", EAST), ("US Pacific", PACIFIC)]),
    (r"\bIST\b", [("India", "Asia/Kolkata")]), (r"\bSGT\b", [("Singapore", "Asia/Singapore")]), (r"\bJST\b", [("Japan", "Asia/Tokyo")]),
    (r"\b(?:AEST|AEDT|AET)\b", [("Eastern Australia", "Australia/Sydney")]), (r"\bNZ[SD]?T\b", [("New Zealand", "Pacific/Auckland")]),
    (r"\bGST\b", [("Gulf", "Asia/Dubai")]), (r"\bWAT\b", [("West Africa", "Africa/Lagos")]), (r"\bEAT\b", [("East Africa", "Africa/Nairobi")]), (r"\bSAST\b", [("South Africa", "Africa/Johannesburg")]))]
OFFSET = re.compile(r"\b(?:UTC|GMT) ?([+\-−–±]) ?(\d{1,2})(?::?([0-5]\d))?\b|\b(?:UTC|GMT)\b(?! ?[+\-−–±] ?\d)")
ABOUT_HOURS = re.compile(r"time ?zone|overlap|(?:working|business|core|office|flexible) hours|hours? (?:of|difference)|work(?:ing)? (?:in|within|on|during|across|around)|\bhours\b|availab|\d ?(?:am|pm)\b|\d{1,2}:\d\d", re.I)
NOT_HOURS = re.compile(r"\b(appl(?:y|ications?) (?:by|close|before)|deadline|closes?|webinar|posted|published|event|updated|last date|occasional(?:ly)?)\b", re.I)
GIVE = re.compile(r"(?:±|\+ ?/ ?[-−–]|plus or minus|within|up to|no more than|maximum(?: of)?) ?(\d{1,2}|one|two|three|four|five|six)(?: ?(?:-| ))?(?:hours?|hrs?|h)\b", re.I)
NEEDS = re.compile(r"(\d{1,2}|one|two|three|four|five|six|seven|eight)(?:[-– ]?\d?)?\+?[- ]?(?:hours?|hrs?)(?: \w+){0,4} overlap|overlap\w*(?: \w+){0,5} (\d{1,2}|one|two|three|four|five|six|seven|eight)\+?[- ]?(?:hours?|hrs?)", re.I)
CLOCK = re.compile(r"\b(\d{1,2})(?::(\d\d))? ?(am|pm|a\.m\.|p\.m\.)?(?: (?:UTC|GMT|[A-Z]{2,4}))? ?(?:-|–|—|to|until|and) ?(\d{1,2})(?::(\d\d))? ?(am|pm|a\.m\.|p\.m\.)?(?![\w/])", re.I)
WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight".split())}
PLACES = {
    "united states": [("US Eastern", EAST), ("US Pacific", PACIFIC)], "canada": [("Eastern Canada", "America/Toronto"), ("Western Canada", "America/Vancouver")], "united kingdom": [("UK", "Europe/London")],
    "australia": [("Eastern Australia", "Australia/Sydney")], "new zealand": [("New Zealand", "Pacific/Auckland")],
    **{name: [(name.title(), zone)] for name, zone in (x.split(":") for x in """ireland:Europe/Dublin portugal:Europe/Lisbon germany:Europe/Berlin france:Europe/Paris spain:Europe/Madrid italy:Europe/Rome
netherlands:Europe/Amsterdam belgium:Europe/Brussels luxembourg:Europe/Luxembourg switzerland:Europe/Zurich austria:Europe/Vienna poland:Europe/Warsaw czechia:Europe/Prague slovakia:Europe/Bratislava
hungary:Europe/Budapest slovenia:Europe/Ljubljana croatia:Europe/Zagreb serbia:Europe/Belgrade denmark:Europe/Copenhagen sweden:Europe/Stockholm norway:Europe/Oslo finland:Europe/Helsinki estonia:Europe/Tallinn
latvia:Europe/Riga lithuania:Europe/Vilnius romania:Europe/Bucharest bulgaria:Europe/Sofia greece:Europe/Athens cyprus:Asia/Nicosia malta:Europe/Malta turkey:Europe/Istanbul israel:Asia/Jerusalem egypt:Africa/Cairo
morocco:Africa/Casablanca tunisia:Africa/Tunis algeria:Africa/Algiers nigeria:Africa/Lagos ghana:Africa/Accra kenya:Africa/Nairobi india:Asia/Kolkata pakistan:Asia/Karachi bangladesh:Asia/Dhaka philippines:Asia/Manila
singapore:Asia/Singapore malaysia:Asia/Kuala_Lumpur thailand:Asia/Bangkok vietnam:Asia/Ho_Chi_Minh japan:Asia/Tokyo taiwan:Asia/Taipei argentina:America/Argentina/Buenos_Aires colombia:America/Bogota chile:America/Santiago
peru:America/Lima uruguay:America/Montevideo ukraine:Europe/Kyiv iceland:Atlantic/Reykjavik qatar:Asia/Qatar""".split())},
    "south africa": [("South Africa", "Africa/Johannesburg")], "south korea": [("South Korea", "Asia/Seoul")], "united arab emirates": [("the Emirates", "Asia/Dubai")], "saudi arabia": [("Saudi Arabia", "Asia/Riyadh")], "hong kong": [("Hong Kong", "Asia/Hong_Kong")],
}


def _count(text):
    return WORDS.get(text.lower()) if text.lower() in WORDS else int(text)


def _clock(piece):
    """The hours a sentence gives, in minutes after midnight, or None."""
    for m in CLOCK.finditer(piece):
        h1, h2, first, last = int(m[1]), int(m[4]), (m[3] or m[6] or "").lower()[:1], (m[6] or "").lower()[:1]
        if not (last or m[2] and m[5]) or h1 > 24 or h2 > 24:
            continue
        if last:
            if h1 > 12 or h2 > 12:
                continue
            if not m[3] and last == "p" and h1 > h2 and h1 != 12:  # 9-5pm
                first = "a"
            h1, h2 = h1 % 12 + 12 * (first == "p"), h2 % 12 + 12 * (last == "p")
        start, end = h1 * 60 + int(m[2] or 0), h2 * 60 + int(m[5] or 0)
        if 60 <= end - start <= 14 * 60:
            return [start, end]
    return None


def hours(job):
    """{"from": "post" or "place", "zones": [{"name", "zone"}], "band": [low, high] in hours from UTC, "give", "needs", "window", "quote"} or None."""
    if not core.is_remote(job):
        return None
    out = {"from": "post", "zones": [], "band": None, "give": None, "needs": None, "window": None, "quote": ""}
    text = "\n".join(str(job.get(k) or "") for k in ("title", "description"))[:60000]
    for piece in core._pieces(text):
        if not ABOUT_HOURS.search(piece) or NOT_HOURS.search(piece):
            continue
        zones, offsets = [], []
        for m in OFFSET.finditer(piece):
            sign, whole = m[1], int(m[2] or 0) + int(m[3] or 0) / 60
            if whole > 14:
                continue
            offsets += [-whole, whole] if sign == "±" else [-whole if sign and sign != "+" else whole]
        if not offsets or not re.search(r"\bto\b|\bbetween\b|[-–] ?(?:UTC|GMT)", piece):
            for pattern, places in ZONES:
                if pattern.search(piece):
                    zones += [p for p in places if p not in zones]
        if len(set(offsets)) > 1:
            out.update(band=[min(offsets), max(offsets)])
        elif offsets and not zones:
            zones = [(f"UTC{offsets[0]:+g}" if offsets[0] else "UTC", offsets[0])]
        needs = NEEDS.search(piece)
        if zones or out["band"]:
            give, window = GIVE.search(piece), _clock(piece)
            if window and len(set(offsets)) == 1 and zones[0][1] != offsets[0]:  # "14:00 to 18:00 UTC (10 to 14 ET)": the clock is the one in UTC
                zones = [(f"UTC{offsets[0]:+g}" if offsets[0] else "UTC", offsets[0])]
            out.update(zones=[{"name": n, "zone": z} for n, z in zones[:3]], quote=piece.strip(" -•*")[:220], window=window,
                       give=_count(give[1]) if give and not needs else None, needs=_count(needs[1] or needs[2]) if needs else None)
            return out
    named = facts.job_countries(job)
    if named and len(named) <= 2 and not core.WORLD.search(str(job.get("location") or "")):
        zones = [z for name in sorted(named) for z in PLACES.get(name, [])]
        if zones:
            return {**out, "from": "place", "zones": [{"name": n, "zone": z} for n, z in zones[:3]]}
    return None


def read(job):
    return {"pay": pay(job), "hours": hours(job)}
