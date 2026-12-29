"""What nearly every form asks again: permits, sponsorship, pay, current job, start date. The person says it once, in their profile.

Only used where the person checks the form before it is sent. Every answer here follows from something they said, never from a
hunch: a question that names no country, or one this can't read, is left to them. Plain functions, no database and no network.
"""
import re

from . import history

COUNTRIES = {  # how forms name the countries that remote jobs ask about most: one pattern each, on lower-case text with "US" kept
    "united states": r"\bUS\b|\bUSA\b|\bU\.S\.(A\.)?|(?i:\bunited states\b|\bamerica\b(?!n))", "united kingdom": r"\bUK\b|\bU\.K\.|(?i:\bunited kingdom\b|\bgreat britain\b|\bengland\b)",
    "germany": r"(?i:\bgermany\b|\bdeutschland\b)", "netherlands": r"(?i:\bnetherlands\b|\bholland\b)", "united arab emirates": r"\bUAE\b|(?i:\bemirates\b)",
    "czechia": r"(?i:\bczech(ia| republic)\b)", "south korea": r"(?i:\bkorea\b)", "turkey": r"(?i:\bturkey\b|\bt[üu]rkiye\b)", "algeria": r"(?i:\balgeria\b|\balg[ée]rie\b)",
    **{c: rf"(?i:\b{c}\b)" for c in "afghanistan albania argentina armenia australia austria azerbaijan bahrain bangladesh belgium bolivia bosnia brazil bulgaria cambodia cameroon canada chile china colombia "
       "croatia cyprus denmark ecuador egypt estonia ethiopia finland france georgia ghana greece guatemala hungary iceland india indonesia iran iraq ireland israel italy japan jordan kazakhstan kenya kuwait latvia "
       "lebanon libya lithuania luxembourg malaysia malta mexico moldova montenegro morocco myanmar nepal nicaragua nigeria norway oman pakistan panama paraguay peru philippines poland portugal qatar "
       "romania russia rwanda senegal serbia singapore slovakia slovenia spain sudan sweden switzerland syria taiwan tanzania thailand tunisia uganda ukraine uruguay uzbekistan venezuela vietnam yemen zambia zimbabwe".split()},
    "new zealand": r"(?i:\bnew zealand\b)", "south africa": r"(?i:\bsouth africa\b)", "saudi arabia": r"(?i:\bsaudi\b)", "sri lanka": r"(?i:\bsri lanka\b)", "costa rica": r"(?i:\bcosta rica\b)", "hong kong": r"(?i:\bhong kong\b)"}
# "San Francisco, California" is in the United States. Georgia, New York and Washington are left out, because they can be read in another way.
AMERICAN = re.compile(r"[\w .'-]+, (Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|"
                      r"Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|"
                      r"Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|West Virginia|Wisconsin|Wyoming)")
FIELDS = ("pay", "start", "adult")  # text the person fills in. work_in is a list of countries

PERMIT = re.compile(r"(authori[sz]ed|authori[sz]ation|eligible|eligibility|right|permitted|allowed|entitled|able) (to|for) ((legally|lawfully) )?(work|employment)|work (authori[sz]ation|permit)", re.I)
SPONSOR = re.compile(r"\b(requir\w*|need\w*)\b.{0,80}\b(sponsor\w*|visa)\b|\bsponsor\w*\b.{0,40}\b(required|needed)\b", re.I)
WITHOUT = re.compile(r"without .{0,60}(sponsor|restriction|visa)", re.I)
TWISTED = re.compile(r"\b(denied|refused|revoked|expir\w*|restrictions? on|unable|other than|any reason|not (be )?((legally|lawfully|currently) )?(authori[sz]ed|eligible|permitted|allowed|able))\b"  # asks something else about a permit
                     r"|\b(need|require)\b(?!.{0,80}\b(sponsor\w*|visa)\b)", re.I)
MIXED = re.compile(r"\b(citizen\w*|green card|permanent resident|clearance|on what basis|which|what|please (explain|describe|specify)|if (yes|so|no|not))\b", re.I)
LIVES = re.compile(r"^(are you|do you) (currently )?(based|located|living|live|reside|residing) in\b", re.I)
PAY = re.compile(r"\b(salary|compensation|pay|rate)\b.{0,40}\b(expect\w*|requirements?|desired|range)\b|\b(expected|desired|target|minimum) .{0,30}\b(salary|compensation|pay|rate)\b", re.I)
START = re.compile(r"notice period|(when|how soon) (can|could|would|are) you .{0,30}(start|begin|available|join)|(earliest|available|possible|preferred) (start|starting)( date)?|start date|date available", re.I)
ADULT = re.compile(r"^((please )?confirm (that )?|i confirm (that )?)?(are you|you are|i am)( currently| legally)? ?(at least|over|above)?( the age of)? (18|eighteen)( years)?( of age| old)?( or (older|over|above))?\b(?! *(months|cm|kg|or (younger|under)|to |-|–|\d))", re.I)
HEARD = re.compile(r"how did you (hear|find|learn|come across)|where did you (hear|find|see)|what brought you to this|^source$|referral source", re.I)
TITLE = re.compile(r"^(most recent|current|latest|present)( ?/ ?(current|most recent))? (job |position ?/? ?)?(job title|title|role|position)\W*$|^current position ?/ ?title\W*$", re.I)
COMPANY = re.compile(r"^(most recent|current|latest|present)( ?/ ?(current|most recent|previous))? (company|employer|organi[sz]ation)( name)?\W*$|^where (have you most recently worked|are you currently (employed|working)( or where were you last employed)?)\W*$", re.I)
FORMER = re.compile(r"(have you )?(previously|ever|formerly|already|before)?.{0,30}\b(worked (at|for|with)|been employed (by|at|with)|former .{0,40}employee|employed (by|at))\b", re.I)
LEVEL = re.compile(r"\b(level|proficiency|fluen\w*)\b.{0,20}\b(in|of) (?P<a>[A-Z]\w+)|\b(?P<b>[A-Z]\w+) (language )?(level|proficiency|skills)\b")
FLUENT = re.compile(r"^((?i:do you speak) (?P<a>[A-Z]\w+) fluently|(?i:are you fluent in) (?P<b>[A-Z]\w+))\W*$")
SPOKEN = re.compile(r"^(what|which) (other )?languages?(\(s\))? (do|can|are) you (speak|fluent)", re.I)
SCHOOL = re.compile(r"^(school|university|college)( name)?\W*$|^(most recent )?(school|university) (attended|name)\W*$", re.I)
# These have to match the whole question, because one word more can turn it into another one.
HOME = re.compile(r"(please (indicate|provide|enter|state|share|list|confirm) |what (is|are) )?your (current )?(city|town), (state|province|region|county)( ?(/|or) ?(state|province|region|county))*,? (and|&) country( of residence)?\W*", re.I)
MAY_WORK = re.compile(r"(in )?(what|which) countr(y|ies|y\(ies\)) (do you (currently )?have (the |an )?(unrestricted |legal |full )?(right|authori[sz]ation|permission) to work|"
                      r"are you (currently )?((legally|lawfully) )?(authori[sz]ed|eligible|permitted|allowed|entitled) to work)( in)?( without (visa )?sponsorship| without a visa)?\W*", re.I)
SPEAKS = re.compile(r"(language skill(s|\(s\))?|(spoken )?languages|languages (spoken|you speak)|(what|which) languages?(\(s\))? (do|can) you speak)\W*((please )?(check|select|tick|choose) all that apply\W*)?", re.I)
LAST_SCHOOL = re.compile(r"(what|which) (university|college|school)( (or|/) (university|college|school))? (are you (currently )?attending or )?did you (last|most recently) attend\W*(please (select|choose) \W?other\b[^.]*\W*)?", re.I)


def countries(text):
    text = re.sub(r"\bnorthern ireland\b", "United Kingdom", re.sub(r"\bnew mexico\b", "United States", text or "", flags=re.I), flags=re.I)
    return {name for name, pattern in COUNTRIES.items() if re.search(pattern, text)}


def job_countries(job):
    place = job.get("location") or ""
    if re.search(r"\bgeorgia\b", place, re.I) and not re.search(r"\b(tbilisi|batumi)\b", place, re.I):  # the state or the country
        return set()
    return countries(place) or ({"united states"} if AMERICAN.fullmatch(place.strip()) else set())


def tick_languages(spoken, options):
    """An option for every language in the profile. None when one isn't offered, or is known too little to say so unasked."""
    if any(re.match(r"(basic|beginner|elementary|a[12])\b", x.get("level") or "", re.I) for x in spoken):
        return None
    hits = [[o for o in options if re.fullmatch(rf"{re.escape(x['name'])}( \([A-Za-z]{{2,4}}\))?", o.strip(), re.I)] for x in spoken]
    return [h[0] for h in hits] if hits and all(len(h) == 1 for h in hits) else None


def last_school(profile, options):
    """The option for the school that the person went to last. None when the dates don't say which that was."""
    schools = history.rows("education", profile)
    ends = [history.points(x.get("dates"))[1] for x in schools]
    if len(schools) > 1:
        if None in ends:
            return None
        schools = [max(zip(ends, schools), key=lambda x: (9999, 0) if x[0] == "now" else (x[0][0], x[0][1] or 0))[1]]
    plain = lambda s: re.sub(r"^the | \[[\w .-]+\]$", "", s.strip().lower())  # some lists add the place: "University of Example [England]"
    hits = [o for o in options if schools and plain(o) == plain(schools[0]["place"])]
    return hits[0] if len(hits) == 1 else None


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
    """The answer to one question, or None. A list when several options are to be ticked. same_pay(label, answer) says whether an amount is for the same currency and period."""
    facts, may, jobs = profile.get("facts") or {}, set(), profile.get("experience") or []
    may |= countries(", ".join(facts.get("work_in") or []))
    plain_label = re.sub(r"\b(country|location) (for|in|to) which (you are|you're|you have|you) (currently )?appl(ying|ied)\b", "this country", label, flags=re.I)
    if may and not MIXED.search(plain_label):
        named = countries(label) - ({"georgia"} if "united states" in countries(label) else set())
        if not named and re.search(r"(where|in which) (this|the) (role|job|position)|this (country|location)|the country\b|\bto work here\b", label, re.I):
            named = job_countries(job)
        if not named and re.search(r"\byour (current )?(location|country)|country of residence|where you (live|reside|are based)", label, re.I):
            named = countries(profile.get("country") or "")
        if not named and not re.search(r"\b(EU|EEA|EMEA|APAC|LATAM|Europe\w*|Schengen|Africa|Asia|America\w*|your)\b", label):  # then it's about where the job is
            named = job_countries(job)
        if len(named) == 1:
            allowed = named <= may
            sponsor, permit = SPONSOR.search(label), PERMIT.search(label)
            if permit and not TWISTED.search(label) and (WITHOUT.search(label) or not sponsor):
                return yes_no(allowed, options, kind)
            if sponsor and not re.search(r"\b(not|without|don't)\b", label, re.I):
                return yes_no(not allowed, options, kind)
    if not options and kind in ("text", "textarea"):
        if MAY_WORK.fullmatch(label):
            return ", ".join(facts.get("work_in") or []) or None
        if HOME.fullmatch(label) and profile.get("city") and profile.get("country"):
            return ", ".join(dict.fromkeys(x for x in (profile["city"], profile.get("region"), profile["country"]) if x))
    if LIVES.search(label):
        named, home = countries(label), countries(profile.get("country") or "")
        if len(named) != 1 or not home:
            return None
        more = re.sub(r"\b(the|currently|right now|today)\b|\W", "", re.sub(COUNTRIES[min(named)], "", LIVES.sub("", label)), flags=re.I)  # a city, or "or willing to relocate"
        return yes_no(named == home, options, kind) if not more else None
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
    if kind == "checkboxes" and SPEAKS.fullmatch(label):
        return tick_languages(spoken, options)
    fluent = FLUENT.search(label)
    if fluent:  # a lower level is for the person to judge
        level = next((x.get("level") or "" for x in spoken if x["name"].lower() == (fluent["a"] or fluent["b"]).lower()), "")
        return yes_no(True, options, kind) if re.match(r"(native|fluent|bilingual|mother|c2)\b", level, re.I) else None
    asked = LEVEL.search(label)
    if asked:
        level = next((x.get("level") for x in spoken if x["name"].lower() == (asked["a"] or asked["b"]).lower()), None)
        return (pick(options, rf"\b{re.escape(level)}\b") if options else level if kind in ("text", "textarea") else None) if level else None
    if SPOKEN.search(label) and not options and kind in ("text", "textarea"):
        return ", ".join(x["name"] + (f" ({x['level']})" if x.get("level") else "") for x in spoken) or None
    if options and kind in ("select", "radio", "combobox") and LAST_SCHOOL.fullmatch(label):
        return last_school(profile, options)
    if SCHOOL.search(label) and profile.get("education") and kind in ("text", "combobox") and not options:
        return profile["education"][0].get("place") or None
    return None
