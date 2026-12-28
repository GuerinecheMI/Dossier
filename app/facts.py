"""What nearly every form asks again: permits, sponsorship, pay, current job, start date. The person says it once, in their profile.

Only used where the person checks the form before it is sent. Every answer here follows from something they said, never from a
hunch: a question that names no country, or one this can't read, is left to them. Plain functions, no database and no network.
"""
import re

COUNTRIES = {  # how forms name the countries that remote jobs ask about most: one pattern each, on lower-case text with "US" kept
    "united states": r"\bUS\b|\bUSA\b|\bU\.S\.(A\.)?|(?i:\bunited states\b|\bamerica\b(?!n))", "united kingdom": r"\bUK\b|\bU\.K\.|(?i:\bunited kingdom\b|\bgreat britain\b|\bengland\b)",
    "germany": r"(?i:\bgermany\b|\bdeutschland\b)", "netherlands": r"(?i:\bnetherlands\b|\bholland\b)", "united arab emirates": r"\bUAE\b|(?i:\bemirates\b)",
    "czechia": r"(?i:\bczech(ia| republic)\b)", "south korea": r"(?i:\bkorea\b)", "turkey": r"(?i:\bturkey\b|\bt[üu]rkiye\b)", "algeria": r"(?i:\balgeria\b|\balg[ée]rie\b)",
    **{c: rf"(?i:\b{c}\b)" for c in "afghanistan albania argentina armenia australia austria azerbaijan bahrain bangladesh belgium bolivia bosnia brazil bulgaria cambodia cameroon canada chile china colombia "
       "croatia cyprus denmark ecuador egypt estonia ethiopia finland france georgia ghana greece guatemala hungary iceland india indonesia iran iraq ireland israel italy japan jordan kazakhstan kenya kuwait latvia "
       "lebanon libya lithuania luxembourg malaysia malta mexico moldova montenegro morocco myanmar nepal nicaragua nigeria norway oman pakistan panama paraguay peru philippines poland portugal qatar "
       "romania russia rwanda senegal serbia singapore slovakia slovenia spain sudan sweden switzerland syria taiwan tanzania thailand tunisia uganda ukraine uruguay uzbekistan venezuela vietnam yemen zambia zimbabwe".split()},
    "new zealand": r"(?i:\bnew zealand\b)", "south africa": r"(?i:\bsouth africa\b)", "saudi arabia": r"(?i:\bsaudi\b)", "sri lanka": r"(?i:\bsri lanka\b)", "costa rica": r"(?i:\bcosta rica\b)", "hong kong": r"(?i:\bhong kong\b)"}
FIELDS = ("pay", "start", "adult")  # text the person fills in. work_in is a list of countries

PERMIT = re.compile(r"(authori[sz]ed|authori[sz]ation|eligible|eligibility|right|permitted|allowed|entitled|able) (to|for) ((legally|lawfully) )?(work|employment)|work (authori[sz]ation|permit)", re.I)
SPONSOR = re.compile(r"\b(requir\w*|need\w*)\b.{0,80}\b(sponsor\w*|visa)\b|\bsponsor\w*\b.{0,40}\b(required|needed)\b", re.I)
WITHOUT = re.compile(r"without .{0,60}(sponsor|restriction|visa)", re.I)
MIXED = re.compile(r"\b(citizen\w*|green card|permanent resident|clearance|on what basis|which|what|please (explain|describe|specify)|if (yes|so|no|not))\b", re.I)
LIVES = re.compile(r"^(are you|do you) (currently )?(based|located|living|live|reside|residing) in\b", re.I)
PAY = re.compile(r"\b(salary|compensation|pay|rate)\b.{0,40}\b(expect\w*|requirements?|desired|range)\b|\b(expected|desired|target|minimum) .{0,30}\b(salary|compensation|pay|rate)\b", re.I)
START = re.compile(r"notice period|(when|how soon) (can|could|would|are) you .{0,30}(start|begin|available|join)|(earliest|available|possible|preferred) (start|starting)( date)?|start date|date available", re.I)
ADULT = re.compile(r"(at least|over|are you) (18|eighteen)( years)?|18 years (of age|old) or older", re.I)
HEARD = re.compile(r"how did you (hear|find|learn|come across)|where did you (hear|find|see)|what brought you to this|^source$|referral source", re.I)
TITLE = re.compile(r"^(most recent|current|latest|present)( ?/ ?(current|most recent))? (job |position ?/? ?)?(job title|title|role|position)\W*$|^current position ?/ ?title\W*$", re.I)
COMPANY = re.compile(r"^(most recent|current|latest|present)( ?/ ?(current|most recent|previous))? (company|employer|organi[sz]ation)( name)?\W*$|^where (have you most recently worked|are you currently (employed|working)( or where were you last employed)?)\W*$", re.I)
FORMER = re.compile(r"(have you )?(previously|ever|formerly|already|before)?.{0,30}\b(worked (at|for|with)|been employed (by|at|with)|former .{0,40}employee|employed (by|at))\b", re.I)
LEVEL = re.compile(r"\b(level|proficiency|fluen\w*)\b.{0,20}\b(in|of) (?P<a>[A-Z]\w+)|\b(?P<b>[A-Z]\w+) (language )?(level|proficiency|skills)\b")
SPOKEN = re.compile(r"^(what|which) (other )?languages?(\(s\))? (do|can|are) you (speak|fluent)", re.I)
SCHOOL = re.compile(r"^(school|university|college)( name)?\W*$|^(most recent )?(school|university) (attended|name)\W*$", re.I)


def countries(text):
    return {name for name, pattern in COUNTRIES.items() if re.search(pattern, text or "")}


def yes_no(answer, options, kind):
    """Yes or No in the form's own words. An option that says more than that isn't chosen."""
    word = "yes" if answer else "no"
    if not options:
        return word.title() if kind in ("text", "textarea", "combobox") else None
    hits = [o for o in options if re.fullmatch(rf"{word}[\s.!]*", o.strip(), re.I)]
    return hits[0] if len(hits) == 1 else None


def pick(options, *patterns):
    for p in patterns:
        hits = [o for o in options if re.search(p, o, re.I)]
        if hits:
            return hits[0]
    return None


def answer(label, kind, options, profile, job, same_pay):
    """The answer to one question, or None. same_pay(label, answer) says whether an amount is for the same currency and period."""
    facts, may, jobs = profile.get("facts") or {}, set(), profile.get("experience") or []
    may |= countries(", ".join(facts.get("work_in") or []))
    if may and not MIXED.search(label):
        named = countries(label) - ({"georgia"} if "united states" in countries(label) else set())
        if not named and re.search(r"(where|in which) (this|the) (role|job|position)|this (country|location)|the country\b|\bto work here\b", label, re.I):
            named = countries(job.get("location") or "")
        if not named and re.search(r"\byour (current )?(location|country)|country of residence|where you (live|reside|are based)", label, re.I):
            named = countries(profile.get("country") or "")
        if not named and not re.search(r"\b(EU|EEA|EMEA|APAC|LATAM|Europe\w*|Schengen|Africa|Asia|America\w*|your)\b", label):  # then it's about where the job is
            named = countries(job.get("location") or "")
        if len(named) == 1:
            allowed = named <= may
            sponsor, permit = SPONSOR.search(label), PERMIT.search(label)
            if permit and (WITHOUT.search(label) or not sponsor):
                return yes_no(allowed, options, kind)
            if sponsor and not re.search(r"\b(not|without|don't)\b", label, re.I):
                return yes_no(not allowed, options, kind)
    if LIVES.search(label):
        named, home = countries(label), countries(profile.get("country") or "")
        return yes_no(named == home, options, kind) if len(named) == 1 and home else None
    if PAY.search(label) and facts.get("pay") and not options:
        amount = re.sub(r"(?<=\d)[ ,](?=\d{3}\b)", "", facts["pay"])
        if not same_pay(label, facts["pay"]):
            return None
        digits = re.findall(r"\d+(?:\.\d+)?", amount)
        return facts["pay"] if kind in ("text", "textarea") else digits[0] if kind == "number" and len(digits) == 1 else None
    if START.search(label) and facts.get("start") and kind in ("text", "textarea") and not options:
        return facts["start"]
    if ADULT.search(label) and facts.get("adult") in ("Yes", "No") and not re.match(r"if\b", label, re.I):
        return yes_no(facts["adult"] == "Yes", options, kind)
    if HEARD.search(label):
        source = job.get("source") or ""
        if not source or source == "Added by you":
            return None
        if not options:
            return source if kind in ("text", "textarea") else None
        return pick(options, rf"^{re.escape(source)}$", r"job ?(board|site)", r"^other( |$|\W)")
    if jobs and not options and kind in ("text", "textarea"):
        if TITLE.search(label):
            return jobs[0].get("title") or None
        if COMPANY.search(label):
            return jobs[0].get("place") or None
    if jobs and FORMER.search(label) and job.get("company"):
        plain = lambda s: re.sub(r"\W", "", (s or "").lower())
        firm = plain(job["company"])
        if firm and firm in plain(label) and all(firm not in plain(x.get("place")) for x in jobs) and len(label) < 160:
            return yes_no(False, options, kind) or pick(options, r"^(no|never)\b[^,;]{0,40}$")
    spoken = [x for x in profile.get("languages") or [] if x.get("name")]
    asked = LEVEL.search(label)
    if asked:
        level = next((x.get("level") for x in spoken if x["name"].lower() == (asked["a"] or asked["b"]).lower()), None)
        return (pick(options, rf"\b{re.escape(level)}\b") if options else level if kind in ("text", "textarea") else None) if level else None
    if SPOKEN.search(label) and not options and kind in ("text", "textarea"):
        return ", ".join(x["name"] + (f" ({x['level']})" if x.get("level") else "") for x in spoken) or None
    if SCHOOL.search(label) and profile.get("education") and kind in ("text", "combobox") and not options:
        return profile["education"][0].get("place") or None
    return None
