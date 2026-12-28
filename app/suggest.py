"""What someone probably wants, read from their own profile. Only suggestions: the person confirms or changes every one."""
import re
import unicodedata
from collections import Counter
from datetime import date

from . import skills

# (words that point to a field, the group of skills that belongs to it, job titles to look for with the usual ones first)
FIELDS = [(re.compile(words, re.I), group, titles) for words, group, titles in (
    (r"network|r[ée]seau|\bnoc\b|t[ée]l[ée]com|voip|wireless", "Networking & telecom", ("Network Engineer", "Network Administrator", "NOC Technician")),
    (r"embedded|embarqu|firmware|\biot\b|fpga|electronic|[ée]lectronique|robotic|mechatronic", "Embedded & IoT", ("Embedded Engineer", "Firmware Engineer", "IoT Engineer")),
    (r"data (?:analy|scien|engineer)|analytics|machine learning|deep learning|statistic", "Data & AI", ("Data Analyst", "Data Scientist", "Machine Learning Engineer")),
    (r"devops|cloud|\bsre\b|site reliability|kubernetes", "Cloud & DevOps", ("DevOps Engineer", "Cloud Engineer", "Site Reliability Engineer")),
    (r"cyber|(?:information|network|it|application) security|security (?:analyst|engineer)|penetration|\bsoc\b", "Security", ("Security Analyst", "Security Engineer", "SOC Analyst")),
    (r"front[- ]?end|full[- ]?stack|back[- ]?end|\bweb (?:dev|app)", "Web", ("Full Stack Developer", "Frontend Developer", "Backend Developer")),
    (r"software|develop(?:er|ment)|d[ée]velopp|programm(?:er|ing)|computer science|informatique|\bqa\b|\btester\b", "Programming", ("Software Engineer", "Software Developer", "QA Engineer")),
    (r"(?:it|technical|desktop) support|help ?desk|it (?:assistant|technician)|system administrat|sysadmin", "IT support", ("Technical Support", "IT Support Specialist", "System Administrator")),
    (r"video|motion|film|premiere pro|after effects|davinci|final cut|capcut", "", ("Video Editor", "Motion Designer", "Content Editor")),
    (r"design|\bux\b|\bui\b|illustrat|figma|photoshop|indesign|sketch|canva", "Design & video", ("Graphic Designer", "UI Designer", "Product Designer")),
    (r"translat|traduct|interpret|linguist|locali[sz]ation|subtitl|proofread", "Writing & translation", ("Translator", "Localization Specialist", "Proofreader")),
    (r"\bwrit(?:er|ing)|journalis|copywrit|\beditor\b|blog", "", ("Content Writer", "Copywriter", "Content Strategist")),
    (r"marketing|\bseo\b|social media|brand|community manage", "Marketing & sales", ("Marketing Specialist", "Social Media Manager", "Content Marketer")),
    (r"sales|account (?:executive|manager)|business development|cold calling|vente", "", ("Sales Representative", "Account Manager", "Business Development")),
    (r"accountan|accounting|financ|bookkeep|audit|payroll|comptab", "Finance", ("Accountant", "Financial Analyst", "Bookkeeper")),
    (r"project manage|product (?:manage|owner)|scrum|program manage|chef de projet", "Project management", ("Project Manager", "Product Manager", "Project Coordinator")),
    (r"recruit|human resources|\bhr\b|talent acquisition", "", ("Recruiter", "HR Specialist", "Talent Acquisition")),
    (r"customer (?:service|success|care|support)|call cent", "", ("Customer Support", "Customer Success", "Customer Service")),
    (r"teach|tutor|instructor|professor|lecturer|enseign", "", ("Teacher", "Tutor", "Instructor")),
    (r"nurs|medical|clinic|pharmac|health ?care", "", ("Nurse", "Medical Assistant", "Clinical Specialist")),
    (r"paralegal|lawyer|legal|compliance|juridique", "", ("Paralegal", "Legal Assistant", "Compliance Analyst")),
    (r"(?:virtual|administrative|office|executive|personal) assistant|secretar|receptionist|data entry", "", ("Virtual Assistant", "Administrative Assistant", "Data Entry")),
)]
# For someone whose profile says nothing yet: jobs that are often remote, from different fields.
COMMON = ("Customer Support", "Virtual Assistant", "Software Engineer", "Graphic Designer", "Data Analyst", "Content Writer", "Marketing Specialist", "Project Manager", "Accountant", "Translator", "Sales Representative", "Technical Support")

LEVEL = re.compile(r"\b(?:senior|sr|junior|jr|lead|principal|head|interns?|internship|stagiaire|trainee|apprenti\w*|graduate|entry[- ]level|working student|student|[ée]tudiante?|freelance|"
                   r"self[- ]employed|part[- ]time|full[- ]time|remote|contract|volunteer|b[ée]n[ée]vole|i{1,3}|iv)\b\.?", re.I)
# A job title ends in the name of a trade. “Network” alone, what is left of “Network intern”, doesn't.
TRADE = re.compile(r"(?:engineer|developer|programmer|designer|manager|analyst|technician|administrator|specialist|assistant|translator|interpreter|editor|writer|copywriter|accountant|bookkeeper|"
                   r"consultant|scientist|researcher|teacher|tutor|instructor|lecturer|nurse|therapist|recruiter|representative|agent|coordinator|producer|animator|illustrator|photographer|"
                   r"marketer|strategist|architect|tester|operator|buyer|planner|controller|auditor|lawyer|paralegal|moderator|annotator|journalist|economist|surveyor|chemist|biologist)$", re.I)
STUDENT = re.compile(r"\b(?:students?|[ée]tudiante?|undergraduate)\b", re.I)
NOT_PAID_WORK = re.compile(r"\b(?:interns?|internship|stagiaire|trainee|student|[ée]tudiante?|volunteer|b[ée]n[ée]vole)\b", re.I)


def _own_title(text):
    """“Senior Graphic Designer, Example Studio” as a job title to look for: “Graphic Designer”. Empty when nothing useful is left."""
    head = re.split(r",| [-–—|] |\s*[(\[|/]| at | chez | @ ", text or "")[0]
    if STUDENT.search(head) or re.search(r"\bintern\b|\binternship\b|\bstagiaire\b|\bvolunteer\b", head, re.I):
        return ""
    words = " ".join(LEVEL.sub(" ", head).split())
    if not TRADE.search(words) or not 1 <= len(words.split()) <= 4 or len(words) > 40:
        return ""
    return re.sub(r"(?<![\w'’])[a-z]", lambda m: m[0].upper(), words)


def titles(profile):
    """(job titles to offer, how many of them fit well enough to be chosen already)."""
    points, own = Counter(), []

    def see(text, worth):
        for n, (words, _, _) in enumerate(FIELDS):
            if words.search(text or ""):
                points[n] += worth
    for i, x in enumerate(profile["experience"][:6]):
        see(x["title"], max(2, 6 - 2 * i))
        own.append(_own_title(x["title"]))
    see(profile["headline"], 6)
    own.insert(1, _own_title(profile["headline"]))
    for x in profile["education"]:
        see(x["title"], 3)
    for x in profile["projects"][:6]:
        see(x["name"] + " " + x["summary"], 0.5)
    for s in profile["skills"][:40]:
        see(s, 1)
        group = skills.category(s)
        for n, (_, mine, _) in enumerate(FIELDS):
            if mine and mine == group:
                points[n] += 0.6
    best = [n for n, p in points.most_common(4) if p >= 1.5]
    close = [n for n in best if points[n] >= 0.5 * points[best[0]]]
    own = list(dict.fromkeys(t for t in own if t))[:2]
    # The usual title of each field that fits, then the other titles of the best one, then the rest.
    fields = [FIELDS[n][2][0] for n in close[:2]] + (list(FIELDS[best[0]][2]) if best else [])
    chosen = _once(own + fields)[:3]
    return _once(chosen + [t for n in best for t in FIELDS[n][2]] + (list(COMMON) if len(best) < 2 else []))[:12], len(chosen)


def _once(names):
    """Without repeats. “Front-End Developer” and “Frontend Developer” are the same job."""
    out = {}
    for name in names:
        out.setdefault(re.sub(r"[^a-z]", "", name.lower()), name)
    return list(out.values())


# ---------- time ----------

MONTHS = ("jan", "feb|f[ée]v", "mar", "apr|avr", "may|mai", "june?|juin", "jul|juil", "aug|ao[uû]", "sep", "oct", "nov", "dec|d[ée]c")
POINT = re.compile(r"(?:\b([a-zéû]{3,9})\.? |\b(\d{1,2})[/.])?\b((?:19|20)\d\d)\b|\b(present|now|today|current|ongoing|aujourd|pr[ée]sent)", re.I)


def _span(dates, today):
    """(first month, last month) counted from year 0, or None when the dates can't be read."""
    now, found = today.year * 12 + today.month - 1, []
    for word, number, year, still in POINT.findall(dates or ""):
        month = next((i for i, names in enumerate(MONTHS) if re.match(names, word, re.I)), None) if word else int(number) - 1 if number and 1 <= int(number) <= 12 else None
        found.append((now, True) if still else (int(year) * 12 + (month or 0), month is not None))
    if len(found) != 2:
        return None
    (first, _), (last, exact) = found
    last = min(last if exact else last - 1, now)  # “2015 to 2018” is three years, “Jan 2020 to Dec 2020” is all of 2020
    return (first, last) if first <= last else None


def years(profile, today=None):
    """Years of paid work, from the dates. Time in two jobs at once counts once, internships and volunteering don't count."""
    spans = sorted(s for s in (_span(x["dates"], today or date.today()) for x in profile["experience"] if not NOT_PAID_WORK.search(x["title"])) if s)
    months, end = 0, -1
    for first, last in spans:
        months += max(0, last - max(first, end + 1) + 1)
        end = max(end, last)
    return round(months / 6) / 2


def student(profile, today):
    ends = [int(y) for x in profile["education"] for y in re.findall(r"\b(?:19|20)\d\d\b", x["dates"])[-1:]]
    return bool(STUDENT.search(profile["headline"]) or any(y > today.year for y in ends))


# ---------- places ----------

def _key(name):
    plain = "".join(c for c in unicodedata.normalize("NFKD", name or "") if not unicodedata.combining(c)).lower().replace("&", " and ")
    return re.sub(r"[^a-z]", "", re.sub(r"\bsar china\b|\b(?:the|republic of)\b", " ", plain))


EU = "Austria, Belgium, Bulgaria, Croatia, Cyprus, Czechia, Czech Republic, Denmark, Estonia, Finland, France, Germany, Greece, Hungary, Ireland, Italy, Latvia, Lithuania, Luxembourg, Malta, Netherlands, Poland, Portugal, Romania, Slovakia, Slovenia, Spain, Sweden"
EUROPE = EU + (", Albania, Andorra, Belarus, Bosnia & Herzegovina, Faroe Islands, Georgia, Gibraltar, Guernsey, Iceland, Isle of Man, Jersey, Kosovo, Liechtenstein, Moldova, Monaco, Montenegro, "
               "North Macedonia, Norway, Russia, San Marino, Serbia, Switzerland, Ukraine, United Kingdom, UK, Great Britain, England, Scotland, Wales, Vatican City")
NORTH_AFRICA = "Algeria, Egypt, Libya, Morocco, Tunisia"
AFRICA = NORTH_AFRICA + (", Angola, Benin, Botswana, Burkina Faso, Burundi, Cameroon, Cape Verde, Cabo Verde, Central African Republic, Chad, Comoros, Congo, Congo - Brazzaville, Congo - Kinshasa, Côte d'Ivoire, "
                         "Ivory Coast, Djibouti, Equatorial Guinea, Eritrea, Eswatini, Ethiopia, Gabon, Gambia, Ghana, Guinea, Guinea-Bissau, Kenya, Lesotho, Liberia, Madagascar, Malawi, Mali, Mauritania, Mauritius, "
                         "Mayotte, Mozambique, Namibia, Niger, Nigeria, Réunion, Rwanda, São Tomé & Príncipe, Senegal, Seychelles, Sierra Leone, Somalia, South Africa, South Sudan, Sudan, Tanzania, Togo, Uganda, "
                         "Western Sahara, Zambia, Zimbabwe")
MIDDLE_EAST = "Bahrain, Iran, Iraq, Israel, Jordan, Kuwait, Lebanon, Oman, Palestine, Palestinian Territories, Qatar, Saudi Arabia, Syria, Turkey, Türkiye, United Arab Emirates, UAE, Yemen"
ASIA = ("Afghanistan, Armenia, Azerbaijan, Bangladesh, Bhutan, Brunei, Cambodia, China, Hong Kong, India, Indonesia, Japan, Kazakhstan, Kyrgyzstan, Laos, Macao, Malaysia, Maldives, Mongolia, Myanmar, Myanmar (Burma), "
        "Nepal, North Korea, Pakistan, Philippines, Singapore, South Korea, Sri Lanka, Taiwan, Tajikistan, Thailand, Timor-Leste, Turkmenistan, Uzbekistan, Vietnam")
OCEANIA = "Australia, Fiji, French Polynesia, Guam, Kiribati, Marshall Islands, Micronesia, Nauru, New Caledonia, New Zealand, Palau, Papua New Guinea, Samoa, Solomon Islands, Tonga, Tuvalu, Vanuatu"
SOUTH_AMERICA = "Argentina, Bolivia, Brazil, Chile, Colombia, Ecuador, French Guiana, Guyana, Paraguay, Peru, Suriname, Uruguay, Venezuela"
LATIN = SOUTH_AMERICA + ", Belize, Costa Rica, Cuba, Dominican Republic, El Salvador, Guatemala, Haiti, Honduras, Mexico, Nicaragua, Panama, Puerto Rico"
NORTH_AMERICA = "Canada, Mexico, United States, United States of America, USA, US"
CARIBBEAN = "Antigua & Barbuda, Aruba, Bahamas, Barbados, Bermuda, Cayman Islands, Curaçao, Dominica, Grenada, Guadeloupe, Jamaica, Martinique, St. Kitts & Nevis, St. Lucia, St. Vincent & Grenadines, Trinidad & Tobago"
# The names of regions the way job posts write them, the most telling ones first.
REGIONS = [(name, {_key(land) for land in lands.split(", ")}) for name, lands in (
    ("EU", EU), ("Europe", EUROPE), ("Africa", AFRICA), ("Middle East", MIDDLE_EAST), ("MENA", f"{NORTH_AFRICA}, {MIDDLE_EAST}"), ("North America", NORTH_AMERICA), ("LATAM", LATIN), ("Latin America", LATIN),
    ("South America", SOUTH_AMERICA), ("Caribbean", CARIBBEAN), ("Asia", ASIA), ("DACH", "Austria, Germany, Switzerland"), ("Nordics", "Denmark, Finland, Iceland, Norway, Sweden"),
    ("EMEA", f"{EUROPE}, {AFRICA}, {MIDDLE_EAST}"), ("APAC", f"{ASIA}, {OCEANIA}"), ("Americas", f"{NORTH_AMERICA}, {LATIN}, {CARIBBEAN}"))]


def regions(country):
    """The regions a country belongs to, the way job posts name them."""
    key = _key(country)
    return [name for name, lands in REGIONS if key and key in lands]


def wishes(profile, today=None):
    today = today or date.today()
    offered, picked = titles(profile)
    worked = years(profile, today)
    return {"titles": offered, "picked": picked, "job_types": ["Intern", "Part-time"] if student(profile, today) and worked < 2 else [], "regions": regions(profile["country"]), "years": worked}
