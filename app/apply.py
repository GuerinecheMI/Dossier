"""Auto-apply rules: which address to open, and what to put in the form.

Pure functions over plain dicts and lists, with no database, files or network, so they can be ported to JavaScript.
The queue that uses them is in applyqueue.py. The contract is docs/auto-apply.md.
"""
import re
import unicodedata
from urllib.parse import urlsplit

from . import core, facts, history, sources

LABEL_LIMIT = 2000
OPTION_LIMIT = 300
LETTER_FILE = {"name": "cover-letter.txt", "type": "text/plain"}

# ---------- form addresses ----------

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
GREENHOUSE = ("boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io", "job-boards.anz.greenhouse.io")


def _plain_name(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def apply_url(job, boards):
    """The application form of a job, or None. Only these exact hosts are ever opened. job["form"] is the company's own form
    that finder.py found for a job from a job board."""
    return _form_of(job, boards) or (_form_of({"url": job["form"]}, []) if job.get("form") else None)


def _form_of(job, boards):
    try:
        u = urlsplit(job.get("url") or "")
    except ValueError:
        return None
    if u.scheme != "https":
        return None
    host = u.netloc.lower()  # a port or a user name makes it differ from every allowed host
    if host in GREENHOUSE and u.path == "/embed/job_app":
        q = {k: v for k, _, v in (p.partition("=") for p in u.query.split("&"))}
        ok = re.fullmatch(r"[\w-]+", q.get("for", ""), re.A) and re.fullmatch(r"\d+", q.get("token", ""), re.A)
        return f"https://{host}/embed/job_app?for={q['for']}&token={q['token']}" if ok else None
    if host == "apply.workable.com":
        m = re.fullmatch(r"/(?:([a-z0-9-]+)/)?j/([0-9A-Z]{6,14})(?:/apply)?/?", u.path, re.A | re.I)
        return f"https://{host}/{m[1] + '/' if m[1] else ''}j/{m[2].upper()}/apply/" if m else None
    if host in GREENHOUSE:
        m = re.fullmatch(r"/([\w-]+)/jobs/(\d+)/?", u.path, re.A)
        return f"https://{host}/{m[1]}/jobs/{m[2]}" if m else None
    if host in ("jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com"):
        lever = host != "jobs.ashbyhq.com"
        company, tail = (r"[\w-][\w.-]*", "apply") if lever else (r"[\w%-][\w.%-]*", "application")
        m = re.fullmatch(rf"/({company})/({UUID})(?:/{tail})?/?", u.path, re.A | re.I)
        return f"https://{host}/{m[1]}/{m[2]}/{tail}" if m else None
    if job.get("source") != "Greenhouse":
        return None
    found = re.search(r"(?:^|&)gh_jid=(\d+)(?:&|$)", u.query) or re.search(r"/(\d+)/?$", u.path)
    wanted = _plain_name(job.get("company"))
    slugs = {b[1] for b in (sources.read_board(x) for x in boards) if b and b[0] == "greenhouse" and _plain_name(b[1]) == wanted}
    if not found or not wanted or len(slugs) != 1:
        return None
    return f"https://job-boards.greenhouse.io/embed/job_app?for={slugs.pop()}&token={found[1]}"


def posting_id(url):
    """One posting has one id, whichever of its addresses was saved."""
    m = re.search(r"/jobs/(\d+)$|[?&]token=(\d+)$|[?&]gh_jid=(\d+)(?=&|#|$)", url or "")
    if m:
        return "greenhouse:" + (m[1] or m[2] or m[3])
    m = re.match(r"https://apply\.workable\.com/(?:[\w-]+/)?j/(\w+)", url or "", re.I)
    if m:
        return "workable:" + m[1].upper()
    m = re.search(UUID, url or "", re.I)
    return m[0].lower() if m else url


# Sites that ban automation, need an account for everything, or have nothing to do with applying.
NEVER = ("linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "monster.com", "facebook.com", "instagram.com", "google.com", "x.com",
         "twitter.com", "upwork.com", "fiverr.com", "freelancer.com", "github.com", "youtube.com", "t.me", "whatsapp.com")


def other_url(job):
    """The page of a job on any other site, or None. The extension looks for the application form from there."""
    try:
        u = urlsplit(job.get("url") or "")
        host = (u.hostname or "").lower().rstrip(".")
        if u.scheme != "https" or u.port or u.username is not None or not re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", host):
            return None
    except ValueError:
        return None
    if any(host == n or host.endswith("." + n) for n in NEVER) or re.search(r"(^|\.)(indeed|glassdoor|monster|google)\.", host):
        return None
    return u._replace(fragment="").geturl()


def away_url(job):
    """Where to start on any other site: the form trail.py found, or else the job's own page."""
    return (other_url({"url": job["form"]}) if job.get("form") else None) or other_url(job)


def plain_url(url):
    """The address without the parts that only say where a visitor came from."""
    u = urlsplit(url)
    keep = [p for p in u.query.split("&") if p and not re.match(r"(utm_\w*|ref|source|src|gh_src|fbclid|gclid)=", p, re.I)]
    return u._replace(netloc=u.netloc.lower(), path=u.path.rstrip("/"), query="&".join(sorted(keep)), fragment="").geturl()


# ---------- questions ----------

FILLER = set("a an the you your do does is are please kindly of to for at now currently s what".split())
COUNTRIES = (  # capital "US" only, so the word "us" stays a word
    (r"\bthe US\b|\bUS\b|\bUSA\b|\b[Uu]\.[Ss]\.(?:[Aa]\.)?|\b(?i:united states(?: of america)?)\b", " usa_ "),
    (r"\bUK\b|\b[Uu]\.[Kk]\.|\b(?i:united kingdom)\b", " uk_ "),
    (r"\bEU\b|\b(?i:european union)\b", " eu_ "),
)


def _clean(text):
    text = re.sub(r"\s+", " ", str(text or ""))
    return "".join(c for c in text if unicodedata.category(c)[0] != "C").strip()


# Short forms that people and forms use for the same word.
SHORT = {"yrs": "years", "yr": "year", "exp": "experience", "univ": "university", "mgmt": "management", "dept": "department", "qty": "quantity", "tel": "telephone", "approx": "approximately"}


def _tokens(text):
    text = _clean(text).replace("’", "'")
    for pattern, name in COUNTRIES:
        text = re.sub(pattern, name, text)
    text = text.lower()
    text = re.sub(r"\bcan't\b", "can not", text)
    text = re.sub(r"\bwon't\b", "will not", text)
    text = re.sub(r"n't\b", " not", text).replace("cannot", "can not")
    return [SHORT.get(w, w) for w in re.findall(r"[\w+#]+|[$€£¥%<>=]", text.replace("&", " and ").replace("e-mail", "email")) if w not in FILLER]


def same_question(a, b):
    """Far stricter than core.best_answer: the same words in the same order, apart from filler."""
    words = _tokens(a)
    if not words:
        return _clean(a).casefold() == _clean(b).casefold()
    return words == _tokens(b)


def _digest(text):
    """FNV-1a, 64 bit. Keeps two long texts apart after both are cut."""
    n = 0xcbf29ce484222325
    for byte in text.encode("utf-8", "replace"):
        n = ((n ^ byte) * 0x100000001b3) & 0xffffffffffffffff
    return f"{n:016x}"


def clean_label(label):
    label = _clean(str(label or "").replace("*", "").replace("✱", ""))
    label = re.sub(r"\s*\((required|optional)\)\s*$", "", label, flags=re.I)
    return label if len(label) <= LABEL_LIMIT else f"{label[:LABEL_LIMIT]}… #{_digest(label)}"


SECRET = re.compile(r"password|passcode|captcha|card number|credit card|debit card|\bcvv\b|\bcvc\b|\biban\b|bank account|routing number|"
                    r"social security|social insurance|\bssn\b|passport|mot de passe|s[ée]curit[ée] sociale|passeport|carte d'identit[ée]|national (id\b|identity|identification|insurance)|tax (id\b|identification)|"
                    r"\bid (card )?number|driver'?s licen[cs]e number|one[- ]time (code|password)|verification code|security code", re.I)
CONSENT = re.compile(r"\bi (agree|consent|accept|acknowledge|certify|confirm|understand|authori[sz]e|have read)\b|\bconsent\b|\backnowledge|"
                     r"\bagree to\b|\bterms (of|and)\b|\bprivacy (policy|notice|statement)\b|\bdata protection\b|\bgdpr\b|"
                     r"\bby (checking|ticking|submitting|clicking)\b|\bj'(accepte|autorise|ai lu)\b|\bje (consens|certifie|reconnais|confirme)\b|"
                     r"\bconsentement\b|politique de confidentialit|donn[ée]es personnelles|"
                     r"\bich (stimme|willige|akzeptiere|habe .{0,60}gelesen)\b|\beinverstanden\b|datenschutz|\b(acepto|consiento|accetto|acconsento|aceito)\b|"
                     r"(pol[íi]tica|informativa) (de|sulla) privaci?d?a?[dy]", re.I)
DEMOGRAPHIC = re.compile(r"\b(gender|sex|sexual|race|racial|ethnic\w*|disab\w*|veteran|transgender|pronouns?|lgbt\w*|hispanic|"
                         r"latin[oax]|religio\w*|marital|orientation|sexe|handicap\w*)\b", re.I)
AFFIRM = re.compile(r"(yes|i (agree|accept|consent|acknowledge|confirm|understand|certify|have read)|agree|accept|acknowledge|confirm|consent|"
                    r"oui|j'accepte|je (consens|confirme))\b", re.I)
NEGATION = re.compile(r"\b(no|not|never|none|decline|disagree)\b|n't\b", re.I)
# Questions whose right answer depends on which job asks. Their saved answer carries the job's name.
JOB_BOUND = re.compile(r"\b(this|our) (country|location|region|city|office|role|position|job|company|team|organi[sz]ation)\b|"
                       r"\bcountry (where|in which|for which|of)\b|\b(for|with|at|join|joining|why) us\b|\bwork(ed|ing)? here\b|"
                       r"\bapplying (to|for)\b|\b(by|to|of) us\b|\bthe (office|role|position|job|company|team)\b|"
                       r"\b(job|role|posted|listed|advertised|hiring|office|work) (country|location)|"
                       r"\b(listed|above) (countr|state|location|office|cit)|\bon-?site\b|\bin[- ]office\b|\bhybrid\b|\bcommut|"
                       r"\b(relevant|related) (work )?experience\b|\b(this|similar|same) (field|industry|domain|capacity)\b|"
                       # follow-ups mean whatever was asked just before them
                       r"^if (yes|so|no|not|other)\b|^please (specify|explain|elaborate)\W*$|"
                       r"\bhere\b|\bour\b|\b(working|business) hours\b|\brequired time ?zones?\b|"
                       r"\bce poste\b|\bcette (entreprise|offre|soci[ée]t[ée]|r[ée]gion)\b|\bnotre (entreprise|soci[ée]t[ée]|[ée]quipe)\b", re.I)
# The right answer to these depends on where the job is. Without a named country they belong to the job.
RIGHT_TO_WORK = re.compile(r"sponsorship|sponsor (you|your|a|an|my)\b|(requir|need)\w*\b.{0,40}\bsponsor|\bvisa\b|work (permit|authori[sz]ation)|authori[sz]\w* to (legally |lawfully )?work|"
                           r"right to (legally |lawfully )?work|eligib\w+ (to|for) (legally |lawfully )?(work|employment)|"
                           r"(legally|lawfully) (able|permitted|allowed|entitled) to work|"
                           r"autorisation de travail|permis de travail|autoris[ée]e? [àa] travailler", re.I)
PLACE = re.compile(r"\b(usa_|uk_|eu_|h-?1-?b|canada|germany|france|netherlands|spain|italy|ireland|poland|portugal|india|australia|japan|"
                   r"singapore|brazil|mexico|switzerland|sweden|norway|denmark|finland|austria|belgium|uae|emirates|saudi|qatar|algeria|"
                   r"tunisia|morocco|egypt|israel|turkey|romania|europe|schengen|new zealand|south africa|nigeria|kenya|argentina|"
                   r"colombia|china|korea|philippines|estonia|lithuania|czech|greece|hungary|alg[ée]rie|allemagne|[ée]tats-unis)\b", re.I)
SALARY = re.compile(r"salary|compensation|\bpay\b|\b(hourly|daily|day) rate\b|r[ée]mun[ée]ration|salaire|pr[ée]tentions|\bctc\b", re.I)
CURRENCY = re.compile(r"[$€£¥₹]|\b(usd|eur|gbp|dzd|cad|chf|aud|inr|dinars?|dollars?|euros?|pounds?)\b", re.I)
PERIODS = [re.compile(x, re.I) for x in (r"\b(hour|hourly|heure|horaire)\b|/ ?hr?\b", r"\b(day|daily|jour|journalier)\b", r"\b(week|weekly)\b",
                                         r"\b(month|monthly|mois|mensuel)\b", r"\b(year|yearly|annual|annually|annum|annuel|an)\b")]


def _same_period(label, answer):
    """An amount per month must not land in a box that asks for a year. An amount without a period fits only a question without one."""
    asked, given = ({i for i, p in enumerate(PERIODS) if p.search(x)} for x in (label, answer))
    return asked <= given if asked else True


# An option that says more than yes or no. It is only chosen when the person's answer is that whole option.
CLAIM = re.compile(r"\b(citizen\w*|national|resident|residency|green card|permit|holder|clearance|without|but)\b", re.I)

# Profile fields. Unlike core.DIRECT the whole label has to match, because nobody checks the form before it is sent.
_LINK = r"((your|please (provide|share|add) your) )?{}( (profile|url|link|page))*"
DIRECT = (
    (r"(legal |your |preferred )?((first|given)( ?/ ?(first|given))?|fore)[ _-]?names?|pr[ée]nom|vorname|voornaam", "first_name"),
    (r"(legal |your )?((last|family)( ?/ ?(last|family))?[ _-]?names?|surname)|nom de famille|nachname|familienname|apellidos?|cognome|sobrenome|achternaam", "last_name"),
    (r"preferred (first )?name(: enter the name you go by.*)?", "first_name"),
    (r"preferred first (&|and) last name", "full_name"),
    (r"((your|full|legal|candidate|applicant|applicant's|candidate's) )*name|nom complet|(pr[ée]nom et nom|nom et pr[ée]nom)|vor- und nachname|vollst[äa]ndiger name|nombre completo|nombre y apellidos|"
     r"nome completo|nome e cognome|volledige naam", "full_name"),
    (r"((your|primary|contact|personal|confirm|confirm your|repeat|re-enter|re-enter your) )?e-?mail( address| id)?|email confirmation|(adresse )?(e-?mail|courriel|[ée]lectronique)|adresse [ée]lectronique|e-?mail-?adresse|"
     r"correo( electr[óo]nico)?|indirizzo e-?mail|e-?mailadres", "email"),
    (r"((your|mobile|cell|contact|primary) )*(phone|mobile|telephone|cell|cellphone)( number| no)?|tel|(your )?contact number|(num[ée]ro de )?t[ée]l[ée]phone( portable)?|"
     r"telefon(nummer)?|handynummer|mobilnummer|tel[ée]fono( m[óo]vil)?|telefone|numero di telefono|telefoonnummer", "phone"),
    (_LINK.format("linked-?in"), "linkedin"),
    (_LINK.format("git-?hub"), "github"),
    (r"(your |personal )?(website|portfolio)([ /]+(website|portfolio))?( (url|link))?", "website"),
    (r"((what is )?your )?(current )?(city|town)( ?/ ?(town|city))?|city ?/ ?town( ?/ ?\w+)?|city or town|town or city|ville|stadt|wohnort|ciudad|citt[àa]|cidade|woonplaats", "city"),
    (r"(what is your )?(current )?country( of residence)?|country ?/ ?region|country or region|nation|pays( de r[ée]sidence)?|land|pa[íi]s|paese|((in|from) )?(which|what) country (do|are|will) you (currently )?(live|reside|based|located|living|residing|work|working)( in| from)?", "country"),
    (r"((what is )?your )?(current )?location( \(city\))?|where are you (currently )?(based|located)|what is your (current )?(location|country, city,? and time ?zone|country and city|city and country)|what is your current country, city,? and time ?zone", "location"),
    (r"((your|home|current|mailing|postal|residential|permanent|full) )*address( line)?|adresse( postale)?|anschrift|direcci[óo]n|indirizzo", "address"),
    (r"((your|home|current|mailing|residential) )*(street( name| number)?( and (house )?number)?( address)?|address line ?(1|one)|address ?1)|stra(ß|ss)e( und hausnummer)?", "street"),
    (r"(your )?((zip|postal|post) ?code|zip|postcode)( ?(/|or) ?(zip|postal|post)( ?code)?)*|code postal|plz|postleitzahl|c[óo]digo postal", "postcode"),
    (r"(your )?(state|province)( ?(/|or|,) ?(state|province|region|territory|county))*|state of residence|bundesland|wilaya", "region"),
    (r"(cover letter|covering letter|motivation letter|lettre de motivation|anschreiben|motivationsschreiben|"
     r"carta de (presentaci[óo]n|motivaci[óo]n|apresenta[çc][ãa]o)|lettera di (presentazione|motivazione)|motivatiebrief)|message to (the )?(hiring|recruit).*", "letter"),
)


DIRECT_KEYS = {key: pattern for pattern, key in DIRECT}

# What a page itself says a field is for, in the autofill hints meant for browsers. Pages get them wrong, so a hint only counts
# for a short label that can't be about anybody or anything else.
HINTS = {"given-name": "first_name", "family-name": "last_name", "name": "full_name", "email": "email", "tel": "phone",
         "country-name": "country", "country": "country", "address-level2": "city", "address-level1": "region", "postal-code": "postcode", "street-address": "street",
         "address-line1": "street"}
# The country code of a phone number, as a list to choose from.
DIAL = re.compile(r"((mobile |cell )?phone |country )?(country |dial(l)?ing |calling )?(phone )?code|phone country( code)?", re.I)
SOMEBODY = re.compile(r"refer|emergency|supervisor|manager|employer|company|school|universit|recruiter|parent|spouse|friend|contact person|alternat|"
                      r"other|secondary|job|previous|user ?name|nick", re.I)


def hinted(label, hint):
    if hint not in HINTS or len(label) > 60 or "?" in label or any(p.search(label) for p in (SOMEBODY, SECRET, CONSENT, DEMOGRAPHIC, RIGHT_TO_WORK, SALARY, JOB_BOUND)):
        return None
    return HINTS[hint]


def _norm(option):
    return _clean(option)[:OPTION_LIMIT].casefold().rstrip(".")


def _one(value, options, loose):
    """The option a value stands for, or None when that isn't certain."""
    v = _norm(value)
    if not v:
        return None
    exact = [o for o in options if _norm(o) == v]
    if exact:
        return exact[0]
    if v in ("yes", "no"):
        near = [o for o in options if re.match(v + r"(\s*[,.;:!(–—-]|\s+i\b)", _norm(o))]
        if len(near) == 1 and (CLAIM.search(near[0]) or v == "no" and re.search(r"\bi am (\w+ )?authori", near[0], re.I)):
            return None
    elif loose and len(v) >= 3 and not v.isdigit():
        near = [o for o in options if core.has_term(value, o) and bool(NEGATION.search(o)) == bool(NEGATION.search(value))]
    else:
        return None
    return near[0] if len(near) == 1 else None


MOST_OPTIONS = 6000  # some lists of universities have over 3,000


def choose(value, options, multiple=False, loose=False):
    """The chosen option, or a list of them when several may be chosen (one per line). None if any doesn't fit."""
    value = str(value or "")
    whole = _one(value, options, loose)
    if not multiple:
        return whole
    if whole is not None:
        return [whole]
    picks = [_one(part, options, loose) for part in value.split("\n") if part.strip()]
    return list(dict.fromkeys(picks)) if picks and None not in picks else None


def typed(value, kind, layout=""):
    """A free value checked against the field's type. None if it doesn't fit. layout is how a text box wants a date, such as DD/MM/YYYY."""
    value = str(value or "").strip()
    if layout and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        return history.laid_out(value, kind, layout)
    if kind == "month":
        return value[:7] if re.fullmatch(r"\d{4}-\d\d(-\d\d)?", value) else None
    if kind == "number":
        if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", value):
            value = value.replace(",", "")
        return value if re.fullmatch(r"-?\d+(\.\d+)?", value) else None
    if kind == "date":
        return value if re.fullmatch(r"\d{4}-\d\d-\d\d", value) else None
    if kind == "email":
        return value if "@" in value else None
    return value or None


# Two letters stand for one state or province only when the person's country says which list they are from. From JobAppAgent, see NOTICES.md.
STATES = {"united states": dict(x.split(":") for x in (
    "AL:Alabama,AK:Alaska,AZ:Arizona,AR:Arkansas,CA:California,CO:Colorado,CT:Connecticut,DE:Delaware,DC:District of Columbia,FL:Florida,GA:Georgia,HI:Hawaii,ID:Idaho,"
    "IL:Illinois,IN:Indiana,IA:Iowa,KS:Kansas,KY:Kentucky,LA:Louisiana,ME:Maine,MD:Maryland,MA:Massachusetts,MI:Michigan,MN:Minnesota,MS:Mississippi,MO:Missouri,MT:Montana,"
    "NE:Nebraska,NV:Nevada,NH:New Hampshire,NJ:New Jersey,NM:New Mexico,NY:New York,NC:North Carolina,ND:North Dakota,OH:Ohio,OK:Oklahoma,OR:Oregon,PA:Pennsylvania,PR:Puerto Rico,"
    "RI:Rhode Island,SC:South Carolina,SD:South Dakota,TN:Tennessee,TX:Texas,UT:Utah,VT:Vermont,VA:Virginia,WA:Washington,WV:West Virginia,WI:Wisconsin,WY:Wyoming").split(",")),
    "canada": dict(x.split(":") for x in ("AB:Alberta,BC:British Columbia,MB:Manitoba,NB:New Brunswick,NL:Newfoundland and Labrador,NS:Nova Scotia,NT:Northwest Territories,"
                                          "NU:Nunavut,ON:Ontario,PE:Prince Edward Island,QC:Quebec,SK:Saskatchewan,YT:Yukon").split(","))}


def other_names(key, value, profile, options):
    """The option that is the same country or state under another name: "USA" for United States, "Texas" for TX."""
    home = facts.countries(profile.get("country") or "")
    if key == "country":
        name = facts.countries(value)
        hits = [o for o in options if len(name) == 1 and re.fullmatch(rf"(?:the )?(?:{facts.COUNTRIES[next(iter(name))]})(?: of america)?(?: \(\w+\))?\.?", o.strip(), re.I)]
    elif key == "region" and len(home) == 1:
        codes = STATES.get(next(iter(home)), {})
        full = next((n for c, n in codes.items() if value.strip().lower() in (c.lower(), n.lower())), None)
        hits = [o for o in options if full and (o.strip().lower() == full.lower() or codes.get(o.strip().upper()) == full or re.fullmatch(rf"{full}\W+[A-Z]{{2}}\W*|[A-Z]{{2}}\W+{full}", o.strip(), re.I))]
    else:
        return None
    return hits[0] if len(hits) == 1 else None


def dial_code(phone, country, options):
    """The option with the code this number starts with. Several countries share +1, and then the person's country decides."""
    number, found = re.sub(r"[^\d+]", "", phone or ""), []
    for o in options:
        m = re.search(r"\+\s?(\d[\d ]{0,4})", o)
        code = re.sub(r"\D", "", m[1]) if m else ""
        if code and number.startswith("+" + code):
            found.append((len(code), o))
    best = [o for n, o in found if n == max(n for n, _ in found)]
    if len(best) > 1:
        best = [o for o in best if country and facts.countries(o) == facts.countries(country) != set()]
    return best[0] if len(best) == 1 else None


def saved(question, answers, exact=False):
    """The saved answer to this question. Two close matches that disagree count as none."""
    have = [a for a in answers if a.get("answer")]
    wanted = _clean(question).casefold()
    found = [a["answer"] for a in have if _clean(a["question"]).casefold() == wanted]
    if not found and not exact:
        found = [a["answer"] for a in have if same_question(question, a["question"])]
    return found[0] if found and len(set(found)) == 1 else ""


def accepts(accept, file):
    """Whether a file input's accept attribute lets this file through."""
    wanted = [t.strip().lower() for t in str(accept or "").split(",") if t.strip()]
    name, kind = file["name"].lower(), file["type"].lower()
    return not wanted or any(name.endswith(t) if t.startswith(".") else kind == t or t.endswith("/*") and kind.startswith(t[:-1])
                             for t in wanted)


def _file(label, field, letter, resume):
    """(kind to attach or None, reason to stop or None)."""
    required = bool(field.get("required"))
    if re.search(r"cover(ing)?[ _-]?letter|motivation letter|lettre de motivation|anschreiben|motivationsschreiben|carta de (present|motiv|apres)|"
                 r"lettera di (pres|motiv)|motivatiebrief", label, re.I) and not re.search(r"r[ée]sum[ée]|\bcv\b", label, re.I):
        kind, file, missing = "letter", LETTER_FILE if letter else None, ("error", "There is no cover letter to attach")
    elif re.search(r"r[ée]sum[ée]|\bcv\b|curr[íi]cul|lebenslauf|hoja de vida", label, re.I):
        kind, file, missing = "resume", resume, ("no_resume", "Upload a resume in Auto-apply")
        if not file:
            return None, missing  # an application without a resume is not worth sending, even where it is optional
    else:
        return None, ("error", f"The form needs a file Dossier doesn't have: {label[:200]}") if required else None
    if file and accepts(field.get("accept"), file):
        return kind, None
    if not required:
        return None, None
    return None, ("error", f"The form doesn't take the {kind} file: {label[:200]}") if file else missing


def _pays(label, amount):
    """Whether an amount of money answers this question: no other currency is asked for, and the period is the same."""
    asked, given = ({re.sub(r"s$", "", x.lower()) for x in re.findall(CURRENCY, text) if x} for text in (label, amount))
    same = {"$": "usd", "dollar": "usd", "€": "eur", "euro": "eur", "£": "gbp", "pound": "gbp", "dinar": "dzd"}
    asked, given = ({same.get(x, x) for x in s} for s in (asked, given))
    spoken = [i for i, p in enumerate(PERIODS) if p.search(label)]
    return (not asked or bool(asked & given)) and (not spoken or _same_period(label, amount))


def assist_form(fields, profile, answers, letter, job, resume, aliases=None, drafts=None, around=None):
    """The same for a form that the person checks and sends: nothing stops it, and there may be guesses, which get marked.

    Returns {"values", "files", "guesses", "drafted", "questions"}. Guesses come best first, because only a few are used. "drafted" are
    the fields whose guess is an answer that an AI wrote. Consent, permits, pay, private and secret matters are never guessed.
    """
    plan = plan_form(fields, profile, answers, letter, job, resume, aliases, drafts, around)
    guesses, rest, places, drafted, rank = {}, [], history.places(around or fields), [], {}
    for f in fields:
        fid, label = str(f["id"]), clean_label(f.get("label"))
        if label in (aliases or {}) and fid in plan["values"]:  # an AI said what this field asks for, so the person should look
            guesses[fid], rank[fid] = plan["values"].pop(fid), 2
            continue
        if fid in plan["values"] or fid in plan["files"]:
            continue
        if fid in places:  # about one school or past job, where a guess from anywhere else would be wrong
            value = history.answer(places[fid], f, profile, guess=True)
            if value:
                guesses[fid] = value
            continue
        kind, options = str(f.get("type") or "text"), [str(o) for o in f.get("options") or []]
        known = None if kind == "checkbox" or SECRET.search(label) or CONSENT.search(label) or DEMOGRAPHIC.search(label) else facts.answer(label, kind, options, profile, job, _pays)
        if known:
            guesses[fid] = [known] if (f.get("multiple") or kind == "checkboxes") and not isinstance(known, list) else known
            continue
        if kind == "checkbox" or f.get("multiple") \
                or any(p.search(label) for p in (SECRET, CONSENT, DEMOGRAPHIC, RIGHT_TO_WORK, SALARY, SOMEBODY)):
            continue
        draft = (drafts or {}).get(plan["asked"].get(fid))
        if draft:
            guesses[fid] = draft["text"]
            drafted.append(fid)
        else:
            rest.append({**f, "id": fid})
    found, _ = core.match_fields(rest, profile, answers, letter)
    for f in rest:
        value = found.get(f["id"])
        if value and (f.get("options") or typed(value, str(f.get("type")))):
            guesses[f["id"]], rank[f["id"]] = value, 3
    needed = {str(f["id"]) for f in fields if f.get("required")}
    guesses = dict(sorted(guesses.items(), key=lambda g: (g[0] not in needed, rank.get(g[0], 1))))  # from the profile first, a loose likeness last
    return {"values": plan["values"], "files": plan["files"], "guesses": guesses, "drafted": drafted, "questions": plan["questions"], "written": plan["written"]}


def plan_form(fields, profile, answers, letter, job, resume, aliases=None, drafts=None, around=None):
    """What to do with a form. A field's "hint" is its autocomplete attribute. resume is {"name", "type"} of the file to attach, or None.

    around: every field that is on the page now, when fields holds only the new ones. A "format" is how a text box wants a date.
    aliases: labels that the AI recognised, to the profile field they ask for. drafts: question to {"text", "wrong", "send"},
    what the AI wrote. A draft is only filled in when send is true. Otherwise the person gets it with the question.
    Returns {"values", "files", "questions", "stop", "written"}. stop is None or [reason, detail] for needs_you.
    written holds the drafts that were filled in.
    """
    values, files, questions, stops, written, asked = {}, {}, {}, [], {}, {}
    data = dict(profile, letter=letter)
    data["location"] = ", ".join(x for x in (profile.get("city"), profile.get("country")) if x)
    places = history.places(around or fields)
    # "Address" with boxes for the rest next to it means the street, and by itself the whole address.
    apart = any(re.fullmatch(DIRECT_KEYS["postcode"], clean_label(f.get("label")).rstrip(" :?.").lower()) or re.fullmatch(DIRECT_KEYS["city"], clean_label(f.get("label")).rstrip(" :?.").lower())
                for f in around or fields)
    whole = [data.get("street"), " ".join(x for x in (data.get("postcode"), data.get("city")) if x), data.get("region"), data.get("country")]
    data["address"] = data.get("street") if apart or not data.get("street") else ", ".join(x for x in whole if x)
    for f in fields:
        label, kind, required = clean_label(f.get("label")), str(f.get("type") or "text"), bool(f.get("required"))
        fid, multiple = str(f["id"]), bool(f.get("multiple")) or kind == "checkboxes"
        options = [str(o) for o in (f.get("options") or [])[:MOST_OPTIONS]]
        if kind == "file":
            attach, stop = _file(label, f, letter, resume)
            if attach:
                files[fid] = attach
            if stop:
                stops.append(list(stop))
            continue
        if not label:
            if required:
                stops.append(["error", "A required field has no label"])
            continue
        # "Do you have a passport?" asks for no number
        owns = re.match(r"(do|are|have) you\b", label, re.I) and not re.search(r"number|\bno\b", label, re.I)
        secret = SECRET.search(re.sub(r"passport", "", label, flags=re.I) if owns else label)
        if kind == "password" or secret:
            if required:
                stops.append(["captcha" if "captcha" in label.lower() else "error", f"The form asks for something Dossier never fills: {label[:200]}"])
            continue
        key, salary, place = label, bool(SALARY.search(label)) and not CURRENCY.search(label), places.get(fid)
        if place:
            key, salary = history.named(place, label), False
            # What the person said about this very box comes first in a list that has to be searched, because their school may not be in it.
            mine = saved(key, answers, True) if kind == "combobox" and not options else ""
            value = mine or history.answer(place, f, profile)
            if value:
                values[fid] = [value] if multiple else value
                continue
            if kind == "checkbox":
                continue
        elif JOB_BOUND.search(label) or salary or RIGHT_TO_WORK.search(label) and not PLACE.search(" ".join(_tokens(label))):
            where = f", {_clean(job.get('location'))[:100]}" if job.get("location") else ""
            key = f"{label} ({job.get('title') or 'job'} at {job.get('company') or 'this company'}{where})"
        affirm = [o for o in options if AFFIRM.match(_norm(o)) and not NEGATION.search(o)]
        # "Do you have experience with GDPR?" is a question, not a consent
        topic = re.search(r"experience|familiar|knowledge", label, re.I) and not re.search(r"consent|i agree|acknowledge", label, re.I)
        consent = bool(CONSENT.search(label) and not topic) or (len(options) == 1 and len(affirm) == 1)

        def ask(choices, is_consent=False):
            asked[fid] = key
            questions[key] = {"question": key, "type": kind, "options": [o[:OPTION_LIMIT] for o in choices[:MOST_OPTIONS]],
                              "multiple": multiple and choices != ["Yes", "No"], "consent": is_consent}
            draft = (drafts or {}).get(key)
            if draft and not is_consent:
                questions[key].update(draft=draft["text"], doubts=draft["wrong"])

        if consent or kind == "checkbox":  # a tick is the person's word: only their answer to exactly this text
            if consent and not required:
                continue
            answer = _norm(saved(key, answers, exact=True))
            if answer == "no":
                if required:
                    stops.append(["error", f"You answered No to: {label[:300]}"])
                continue
            value = None
            if answer and kind == "checkbox":
                value = "Yes" if answer == "yes" else None
            elif answer and options:
                if answer == "yes":
                    value = _one("yes", options, False) or (affirm[0] if len(affirm) == 1 else None)
                else:
                    value = choose(saved(key, answers, exact=True), options, multiple)
            elif answer == "yes":
                value = "Yes"
            if value:
                values[fid] = [value] if multiple and options and kind != "checkbox" and not isinstance(value, list) else value
            elif required:
                # Without one clearly agreeing option the person picks from the form's own choices.
                ask(options if options and kind != "checkbox" and len(affirm) != 1 else ["Yes", "No"], consent)
            continue
        direct = None
        if not DEMOGRAPHIC.search(label) and not place:
            plain = label.rstrip(" :?.").lower()
            direct = next((k for pattern, k in DIRECT if re.fullmatch(pattern, plain)), None) or hinted(label, str(f.get("hint") or "")) or (aliases or {}).get(label)
            if kind in ("email", "tel") and direct not in (None, {"email": "email", "tel": "phone"}[kind]):
                direct = None
        if direct == "letter" and kind not in ("text", "textarea"):
            direct = None
        choice = kind in ("select", "radio", "checkboxes") or (kind == "combobox" and options)

        def fit(text, loose):
            found = choose(text, options, multiple, loose) if choice else typed(text[:20000], kind, str(f.get("format") or ""))
            if found and multiple and not choice:
                found = [x.strip() for x in found.split("\n") if x.strip()]
            return found
        value = str(data.get(direct) or "") if direct else ""
        value = (fit(value, False) or (choice and not multiple and other_names(direct, value, profile, options)) or fit(value, True)) if value else None
        if direct == "country" and "minor outlying" in str(value).lower():
            value = None
        if not value and choice and not multiple and not place and DIAL.fullmatch(label):
            value = dial_code(profile.get("phone"), profile.get("country"), options)
        if not value:  # nothing in the profile, or nothing the form offers
            answer = saved(key, answers)
            if not answer and salary:  # an amount that names its currency means the same for any job
                answer = saved(label, answers)
                answer = answer if CURRENCY.search(answer) else ""
            exact = saved(key, answers, True) or saved(label, answers, True)  # then the person answered this very question
            if answer and not exact and SALARY.search(label) and not _same_period(label, answer):
                answer = ""
            value = fit(answer, False) if answer else None
        if value:
            values[fid] = value
        elif required:
            draft = (drafts or {}).get(key)
            value = fit(draft["text"], False) if draft and draft["send"] and not options else None
            if value:
                values[fid], written[key] = value, draft["text"]
            else:
                ask(options)
    return {"written": written, "asked": asked, "values": values, "files": files, "questions": list(questions.values())[:40], "stop": stops[0] if stops else None}
