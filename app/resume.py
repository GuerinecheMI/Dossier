"""A resume for one job, built only by selecting, ordering and grouping the user's own facts.

Nothing is reworded here but the names of skills: “k8s” reads “Kubernetes” when that is how the post says it, for the names in
skills.SAME only. When the person asks the AI to tailor a resume, its lines come in as choices["rewrite"], from the
person's own line to the new wording, after the checks in writer.py. A line that changes in the profile loses its rewrite."""
import re
import unicodedata

from . import core, pdf, skills

WEIGHT = {"required": 3, "preferred": 1, "mentioned": 1}
TITLES = ("Summary", "Skills", "Projects", "Experience", "Education", "Languages")
MAX_PROJECTS, MORE_PROJECTS, MIN_SKILLS = 4, 6, 8
GENERIC = set("""a an and the of for in on at to with or junior senior lead intern internship engineer developer remote part time full
contract freelance job role position specialist assistant manager team new mid level entry graduate hybrid""".split())
# Words of four letters or more that say nothing about what a job is. What is left tells which line fits a post the skill list can't read.
PLAIN = """about above across after against align along also always among another around available back based because become been before being below
best better between both bring candidate come company could daily days department different does done down during each easily employee
employer ensure environment even every everyone excellent experience first follow from full further gave gain give good great group handle have help here
high hour ideal include including individual into issue join just keep know knowledge large least like location long look made main make many
member month more most much must need never next nice office often once only opportunity order organization other over part people perform
person place plus position preferred prefer previous provide proven quality range related relevant remote require required requirement
responsible responsibility responsibilities role same several should similar skill small some start strong successful such support take task team than that their
them then there these they thing this those through time together toward under understand understanding until upon used user using very want
week well were what when where which while will willing with within without work worked worker working would year your ability able applicant apply
various overall own""".split()
LANGUAGE_WORK = re.compile(r"translat|interpret|locali[sz]|linguist|transcri", re.I)
# A sentence that starts like this leans on the one before it, so the two move together.
LEANS = re.compile(r"^(also|this|that|these|those|it|its|they|there|then|which|so|and|but|as a result|since|now|later|before|after|however|i am|i also)\b", re.I)
NOTHING = "Nothing in this post relates to it"
SAME_FIELD = "Same field as this job"
# Broad fields. A networking skill still says something in a Linux job that never mentions networks. Video editing doesn't.
FIELDS = {**dict.fromkeys(("Networking & telecom", "Embedded & IoT", "Programming", "Web", "Data & AI", "Cloud & DevOps", "Security",
                           "Databases", "IT support"), "technical"),
          **dict.fromkeys(("Writing & translation", "Languages"), "language"), "Design & video": "creative"}
ROLE_FIELDS = {**dict.fromkeys(core.TECHNICAL, "technical"), "language": "language", "video": "creative", "design": "creative"}

# Headings on the page for skills whose category would read oddly outside IT: Excel isn't "IT support", and logistics isn't "Finance".
HEADINGS = {**dict.fromkeys(("Microsoft Office", "Excel", "Word", "PowerPoint", "Outlook", "Google Sheets", "Google Workspace", "Microsoft 365", "Typing",
                             "Customer support"), "Office and customer service"),
            **dict.fromkeys(("Logistics", "Supply chain", "Procurement", "SAP", "ERP", "Human resources", "Process improvement", "Operations management",
                             "Vendor management"), "Operations")}

# ---------- reading input that may be missing or the wrong type ----------


def _s(value, limit=4000):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    text = " ".join(str(value)[:limit].split())
    return "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cs"))


def _strs_long(value):
    return [x for x in (_s(v, 60000) for v in (value if isinstance(value, list) else [])) if x]


def _strs(value):
    return [x for x in (_s(v) for v in (value if isinstance(value, list) else [])) if x]


def _profile(raw):
    raw = raw if isinstance(raw, dict) else {}
    keys = ("first_name", "last_name", "full_name", "email", "phone", "city", "country", "linkedin", "github", "website",
            "headline", "intro", "summary", "years_experience")
    out = {k: _s(raw.get(k)) for k in keys}
    out["skills"] = _strs(raw.get("skills"))
    groups = {"experience": ("title", "place", "dates", "bullets*", "skills*"), "projects": ("name", "summary", "link", "skills*"),
              "education": ("title", "place", "dates", "notes"), "languages": ("name", "level")}
    for group, fields in groups.items():
        rows = raw.get(group) if isinstance(raw.get(group), list) else []
        clean = [{f.rstrip("*"): _strs(r.get(f[:-1])) if f.endswith("*") else _s(r.get(f)) for f in fields}
                 for r in rows if isinstance(r, dict)]
        out[group] = [r for r in clean if any(v for k, v in r.items() if k != "skills")]
    return out


def _job(raw):
    if not isinstance(raw, dict):
        return None
    out = {k: _s(raw.get(k)) for k in ("title", "company", "location", "job_type")}
    text = raw.get("description")
    out["description"] = text[:60000] if isinstance(text, str) else ""  # line breaks mark the post's sections
    return out


def _choices(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = {k: set(_strs(raw.get(k))) for k in ("hide", "show")}
    for k in ("headline", "summary"):
        out[k] = _s(raw[k]) if isinstance(raw.get(k), str) else None
    out["rewrite"] = _rewrite(raw)
    return out


def _rewrite(raw):
    found = raw.get("rewrite") if isinstance(raw.get("rewrite"), dict) else {}
    pairs = [(_s(old), _s(new)) for old, new in list(found.items())[:100] if isinstance(new, str)]
    return {old: new for old, new in pairs if old and new and old != new}


def clean_choices(raw):
    """What may be stored of the person's choices. An empty headline or summary is a choice too."""
    raw = raw if isinstance(raw, dict) else {}
    out = {k: _strs(raw[k])[:200] for k in ("hide", "show") if isinstance(raw.get(k), list) and _strs(raw[k])}
    out.update({k: _s(raw[k]) for k in ("headline", "summary") if isinstance(raw.get(k), str)})
    if _rewrite(raw):
        out["rewrite"] = _rewrite(raw)
    return out


def clean_made(raw):
    """A stored resume in its exact shape, or None. It can come from a restored backup, so nothing about it is trusted."""
    def rows(value):
        return [x for x in (value if isinstance(value, list) else []) if isinstance(x, dict)]

    def pick(row, *keys):
        return {k: _s(row.get(k), 60000) for k in keys}
    doc, notes, files = (raw.get(k) if isinstance(raw, dict) else None for k in ("doc", "notes", "files"))
    if not isinstance(doc, dict) or not _s(doc.get("name")) or not isinstance(files, dict) \
            or not all(re.fullmatch(rf"[A-Za-z0-9-]{{1,75}}\.{k}", str(files.get(k))) for k in ("pdf", "docx")):
        return None
    notes = notes if isinstance(notes, dict) else {}
    compare = notes.get("compare") if isinstance(notes.get("compare"), dict) else None
    if compare is not None:
        number = lambda v: v if type(v) in (int, float) else None
        compare = {"required": number(compare.get("required")) or 0, "preferred": number(compare.get("preferred")) or 0, "percent": number(compare.get("percent")),
                   **{k: [pick(m, "skill", "level", "via") for m in rows(compare.get(k))] for k in ("matched", "related", "missing")}}
    return {
        "doc": {**pick(doc, "title", "name", "headline"), "contact": [pick(c, "text", "url") for c in rows(doc.get("contact"))],
                "sections": [{"title": _s(x.get("title")), "paragraphs": _strs_long(x.get("paragraphs")),
                              "lines": [pick(y, "label", "text") for y in rows(x.get("lines"))],
                              "entries": [{**pick(y, "title", "side", "sub", "text", "url"), "bullets": _strs_long(y.get("bullets"))} for y in rows(x.get("entries"))]}
                             for x in rows(doc.get("sections"))]},
        "notes": {**{k: [pick(y, "id", "kind", "name", "why") for y in rows(notes.get(k))] for k in ("kept", "left_out")},
                  "compare": compare, "tips": _strs(notes.get("tips"))},
        "files": {k: files[k] for k in ("pdf", "docx")}}


# ---------- facts as they appear on the page ----------


def _name(p):
    return p["full_name"] or " ".join(x for x in (p["first_name"], p["last_name"]) if x)


def _url(value):
    if re.fullmatch(r"https?://[^\s<>\"'\\]+", value, re.I):
        return value
    bare = re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}(/[^\s<>\"'\\]*)?", value, re.I)
    return "https://" + value if bare else ""


def _show(value):
    return re.sub(r"^https?://(www\.)?", "", value, flags=re.I).rstrip("/")


def _contacts(p):
    place = ", ".join(x for x in (p["city"], p["country"]) if x)
    rows = [(p["email"], ""), (p["phone"], ""), (place, "")] + [(_show(p[k]), _url(p[k])) for k in ("linkedin", "github", "website")]
    seen, out = set(), []
    for text, url in rows:
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            out.append({"text": text, "url": url})
    return out


def _pool(p):
    """The skills the user listed, one per meaning: not JS beside JavaScript, but EKS beside Kubernetes. Tags on projects only help with matching: a lab tracker tagged CCNA
    isn't a CCNA. Spoken languages have their own section."""
    spoken, found = {x["name"].casefold() for x in p["languages"]}, {}
    for name in p["skills"]:
        if name.casefold() not in spoken:
            found.setdefault(skills.meaning(name), name)
    return list(found.values())


def _fields(names, title=""):
    found = {FIELDS.get(skills.category(n), skills.category(n)) for n in names} | {ROLE_FIELDS.get(r) for r in core.role_of(title)}
    return found - {"Other", None}


def _spoken(lang):
    return lang["name"] + (f" ({lang['level']})" if lang["level"] else "")


def _summary_source(p, choices):
    return choices["summary"] if choices["summary"] is not None else p["summary"] or p["intro"]


def _blocks(lines):
    """Lines grouped so that one leaning on its neighbour is never separated from it."""
    out = []
    for line in lines:
        if out and LEANS.match(line):
            out[-1].append(line)
        else:
            out.append([line])
    return out


def _known(name):
    """The skills behind a name in the profile: itself, or those named in it, as in “HTML/CSS”."""
    return [skills.canonical(name)] if skills.category(name) != "Other" else list(skills.find_skills(name)) or [name]


# ---------- relevance ----------


def _stem(word):
    short = re.sub(r"(?:ments?|ing|ed|es|s|e)$", "", word)
    return short if len(short) >= 4 else word


def _content(text):
    """{stem: the word as written} for the words that carry meaning, in order."""
    out = {}
    for word in re.findall(r"[^\W\d_]{4,}", text):
        if _stem(word.lower()) not in EMPTY:
            out.setdefault(_stem(word.lower()), word)
    return out


EMPTY = {_stem(w) for w in PLAIN}


class Post:
    def __init__(self, job):
        self.job, self.levels, words = job, {}, []
        if job:
            read = skills.read_post(job)
            for level in ("required", "preferred", "mentioned"):
                for name in read.get(level, []):
                    self.levels.setdefault(name, level)
            words = re.findall(r"[^\W_][\w+#.]*[\w+#]|[^\W_]", job["title"])
        self.words = [w for w in dict.fromkeys(w.lower() for w in words) if len(w) > 2 and w not in GENERIC]
        self.text = job["title"] + "\n" + job["description"] if job else ""
        self.said = skills.spellings(job) if job else {}
        asks = [body for kind, body in skills.sections(job["description"]) if kind not in ("about", "benefits")] if job else []
        self.content = set(_content("\n".join([job["title"]] + asks))) if job else set()
        share = {}
        for name, level in self.levels.items():
            for field in _fields([name]):
                share[field] = share.get(field, 0) + WEIGHT[level]
        self.fields = {f for f, n in share.items() if n >= 0.35 * max(share.values())} | (_fields([], job["title"]) if job else set())

    def weigh(self, names, text):
        """(score, post skills it names, post skills it only demonstrates)."""
        have = {skills.canonical(n) for n in names} | set(skills.find_skills(text))
        shown = set().union(*(skills.related(n) for n in have)) if have else set()
        direct = [s for s in self.levels if s in have]
        near = [s for s in self.levels if s in shown and s not in have]
        score = sum(WEIGHT[self.levels[s]] for s in direct) + sum(WEIGHT[self.levels[s]] / 2 for s in near)
        score += sum(core.has_term(w, text) for w in self.words)
        return score, direct, near

    def shared(self, text):
        """The words a text has in common with what the post asks for, the person's own forms of them."""
        return [word.lower() for stem, word in _content(text).items() if stem in self.content] if self.content else []

    def names(self, name):
        """The post has this very name, a hyphen or a space aside."""
        plain = lambda x: re.sub(r"[\s-]+", " ", x)
        return bool(self.job) and core.has_term(plain(name), plain(self.text))

    def wording(self, name):
        """The skill as the post spells it. The person's own spelling stays when the post has it too, or has no other for the same thing."""
        said = self.said.get(skills.meaning(name), [])
        if not said or not skills.same(name) or any(core.has_term(x, name) for x in said):
            return name
        return said[0]


def _why(post, score, direct, near):
    if not post.job:
        return "Part of your profile"
    if direct:
        return "Matches " + ", ".join(direct[:4])
    if near:
        return "Shows " + ", ".join(near[:4])
    return "Matches words in the job title" if score else NOTHING


# ---------- items ----------


def _items(kind, rows, label):
    """[{id, kind, name, row, pos}]. Twins get #2, #3 by content, so reordering the profile doesn't swap their ids."""
    items = [{"kind": kind, "name": label(r), "row": r, "pos": i} for i, r in enumerate(rows)]
    seen = {}
    for item in sorted(items, key=lambda x: repr(x["row"])):
        row = item["row"]
        key = f"{row['title']}|{row['place']}" if kind in ("experience", "education") else item["name"]
        seen[key] = n = seen.get(key, 0) + 1
        item["id"] = f"{kind}:{key}" + (f"#{n}" if n > 1 else "")
    return items


class Notes:
    def __init__(self, choices):
        self.choices, self.kept, self.left_out = choices, [], []

    def place(self, item, keep, why, dropped_why=None):
        """Records the decision, the user's choice winning over ours. True when the item goes on the page."""
        if item["id"] in self.choices["hide"]:
            keep, why = False, "You hid it"
        elif not keep and item["id"] in self.choices["show"]:
            keep, why = True, "You asked for it"
        elif not keep:
            why = dropped_why or why
        (self.kept if keep else self.left_out).append({"id": item["id"], "kind": item["kind"], "name": item["name"], "why": why})
        return keep


def _rate(post, items, text):
    for item in items:
        item["score"], direct, near = post.weigh(item["row"].get("skills", []), text(item["row"]))
        item["why"] = _why(post, item["score"], direct, near)
        item["fits"] = item["score"] > 0
        if not item["fits"] and post.fields & _fields(item["row"].get("skills", []) + list(skills.find_skills(text(item["row"]))), item["name"]):
            item["fits"], item["why"] = True, SAME_FIELD
        item["direct"], shared = direct, post.shared(text(item["row"]))
        item["shared"] = len(shared)
        if len(shared) > 1 and item["why"] in (NOTHING, SAME_FIELD):  # one word in common can be chance
            item["fits"], item["why"] = True, "Shares words with the post: " + ", ".join(shared[:4])
    return items


def _best(items):
    return sorted(items, key=lambda x: (-x["fits"], -x["score"], -x["shared"], x["pos"]))


def _projects(post, p, notes, most):
    items = _rate(post, _items("project", p["projects"], lambda r: r["name"] or r["summary"][:40] or r["link"]),
                  lambda r: r["name"] + "\n" + r["summary"])
    open_ = [x for x in _best(items) if x["id"] not in notes.choices["hide"]]
    enough = sum(x["fits"] for x in open_) >= 2
    fitting = [x for x in open_ if x["fits"] or not enough]
    chosen, covered = [x["id"] for x in fitting[:MAX_PROJECTS]], {s for x in fitting[:MAX_PROJECTS] for s in x["direct"]}
    for x in fitting[MAX_PROJECTS:]:  # one more when it shows a skill from the post that the others don't
        if len(chosen) < most and not covered.issuperset(x["direct"]):
            chosen.append(x["id"])
            covered.update(x["direct"])
    out = []
    for x in _best(items):
        dropped = NOTHING if enough and not x["fits"] else f"Only your {len(chosen)} closest projects are shown"
        if notes.place(x, x["id"] in chosen, x["why"], dropped):
            out.append(x)
    return out


def _experience(post, p, notes):
    items = _rate(post, _items("experience", p["experience"], lambda r: r["title"] or r["place"] or r["bullets"][0][:40]
                              if r["title"] or r["place"] or r["bullets"] else r["dates"]),
                  lambda r: "\n".join([r["title"]] + r["bullets"]))
    visible = [x for x in items if x["id"] not in notes.choices["hide"]]
    enough = sum(x["fits"] for x in visible) >= 2
    kept = []
    for x in items:
        dated = bool(x["row"]["dates"])
        why = "Kept so your dates have no gaps" if dated and x["why"] == NOTHING else x["why"]
        if notes.place(x, dated or x["fits"] or not enough, why):
            kept.append(x)
    # Dated entries stay in the user's order. Undated ones go ahead of the first entry they beat.
    out = [x for x in kept if x["row"]["dates"]]
    for x in _best([x for x in kept if not x["row"]["dates"]]):
        out.insert(next((i for i, other in enumerate(out) if x["score"] > other["score"]), len(out)), x)
    return out


def _plain_items(post, p, notes, group, kind, label):
    out = []
    for x in _items(kind, p[group], label):
        why = "Your education" if kind == "education" else "A language you speak"
        if notes.place(x, True, why):
            out.append(x["row"])
    return out


def _skill_lines(post, p, notes):
    rows = []
    for pos, name in enumerate(_pool(p)):
        canon = skills.canonical(name)
        known = _known(name)
        score, direct, near = post.weigh(known, "")
        cat = next((c for c in (HEADINGS.get(k) or skills.category(k) for k in known) if c != "Other"), "Other")
        # Only for names the skill list doesn't know: known ones like "Go" need read_post's judgement.
        named = skills.category(name) == "Other" and post.names(name)
        rank = 2 if direct or named else 1 if near else 0
        weight = WEIGHT[post.levels[canon]] if canon in post.levels else score
        why = _why(post, score, direct, near)
        if rank == 2 and not direct:
            why = f"The post names {name}"
        linked = bool(rank) or bool(post.fields & _fields(known))
        if linked and not rank:
            why = SAME_FIELD
        shared = post.shared(name) if cat == "Other" and not linked else []
        if shared:
            linked, why = True, "Shares words with the post: " + ", ".join(shared[:4])
        rows.append({"id": f"skill:{name}", "kind": "skill", "name": name, "pos": pos, "rank": rank, "weight": weight, "why": why,
                     "text": post.wording(name), "exact": bool(post.said.get(skills.meaning(name))), "cat": cat, "linked": linked, "shared": bool(shared)})
    trim = bool(post.fields) and sum(r["linked"] and not r["shared"] and r["id"] not in notes.choices["hide"] for r in rows) >= MIN_SKILLS
    groups = {}
    for r in rows:
        if notes.place(r, r["linked"] or not trim, r["why"]):
            groups.setdefault(r["cat"], []).append(r)
    order = list(skills.CATEGORIES)
    if len(groups.get("Other", [])) * 2 > sum(map(len, groups.values())):  # a field without categories reads better as one list
        groups = {"": [r for g in groups.values() for r in g]}

    def place(cat):
        members = groups[cat]
        return (cat == "Other", -sum(r["rank"] == 2 for r in members), -sum(r["rank"] == 1 for r in members),
                order.index(cat) if cat in order else len(order))
    return [{"label": cat, "text": ", ".join(r["text"] for r in sorted(groups[cat], key=lambda r: (-r["rank"], -r["weight"], -r["exact"], r["pos"])))}
            for cat in sorted(groups, key=place)]


# ---------- building ----------


def _entry(title="", side="", sub="", text="", url="", bullets=()):
    return {"title": title, "side": side, "sub": sub, "text": text, "url": url, "bullets": list(bullets)}


def _section(title, paragraphs=(), lines=(), entries=()):
    return {"title": title, "paragraphs": [x for x in paragraphs if x], "lines": list(lines), "entries": list(entries)}


def _bullets(post, row):
    blocks = _blocks(row["bullets"])
    rate = lambda text: (-post.weigh([], text)[0], -len(post.shared(text)))
    blocks.sort(key=lambda b: rate("\n".join(b)))
    return [line for block in blocks for line in block]


def _years(p):
    try:
        return float(p["years_experience"] or 0)
    except ValueError:
        return 0.0


def _headline(post, p, choices, experience):
    """The user's headline, unless it's about another field and one of their own job titles fits this one."""
    if choices["headline"] is not None:
        return choices["headline"]
    about = _fields(skills.find_skills(p["headline"]), p["headline"])
    wanted = (_fields([], post.job["title"]) if post.job else None) or post.fields
    if about and wanted and not about & wanted:
        fitting = [x for x in _best(experience) if x["row"]["title"] and wanted & _fields(skills.find_skills(x["row"]["title"]), x["row"]["title"])]
        if fitting:
            return fitting[0]["row"]["title"]
    return p["headline"]


def _tips(post, p, compare):
    tips = []
    if not p["email"]:
        tips.append("Add an email address so employers can reply")
    mine = {k for name in p["skills"] for k in _known(name)}
    texts = [r["name"] + "\n" + r["summary"] for r in p["projects"]] + ["\n".join([r["title"]] + r["bullets"]) for r in p["experience"]]
    seen = set(skills.find_skills("\n".join(texts)))
    # A tag on a project or a job is on no page, so an employer would never see it.
    hidden = [(m["skill"], next((r.get("name") or r.get("title") for r in p["projects"] + p["experience"] if m["via"] in r["skills"]), ""))
              for m in (compare or {}).get("matched", []) if m["level"] != "mentioned" and m["skill"] not in mine | seen]
    for skill, where in [x for x in hidden if x[1]][:2]:
        tips.append(f"The post names {skill}. “{where}” in your profile has it, but your skills don't. Add it there if you know it")
    for level, verb, most in (("required", "asks for", 2), ("preferred", "would like", 1), ("mentioned", "mentions", 1)):
        for m in [m for m in (compare or {}).get("missing", []) if m.get("level") == level][:most]:
            if level != "mentioned" or not tips:
                tips.append(f"The post {verb} {m['skill']}. If you've used it, add it to your profile")
    undated = sum(not e["dates"] for e in p["experience"])
    if undated:
        which = "Your experience entries have no dates" if undated == len(p["experience"]) else "Some experience entries have no dates"
        tips.append(which + ". Many recruiters expect them")
    for e in p["experience"]:
        if e["title"] and not e["bullets"]:
            tips.append(f"Say what you did as {e['title']}. It has no bullet points")
            break
    for x in p["projects"]:
        if x["name"] and not x["summary"]:
            tips.append(f"Add a line saying what {x['name']} does")
            break
    if not (p["summary"] or p["intro"]):
        tips.append("A short summary in your own words helps a reader place you")
    if not _pool(p):
        tips.append("Add the skills you have to your profile")
    return tips[:5]


def build(job, profile, choices=None):
    """More than the usual number of projects only when they add a skill from the post, and never at the cost of another page."""
    made = _build(job, profile, choices, MAX_PROJECTS)
    if not any(x["kind"] == "project" for x in made["notes"]["left_out"]):
        return made
    more = _build(job, profile, choices, MORE_PROJECTS)
    if more["doc"] == made["doc"]:
        return made
    try:
        return more if pdf.page_count(more["doc"]) <= pdf.page_count(made["doc"]) else made
    except pdf.Unsupported:  # another alphabet: the length isn't known
        return made


def _build(job, profile, choices, most):
    job, p, choices = _job(job), _profile(profile), _choices(choices)
    post, notes = Post(job), Notes(choices)
    lines = _skill_lines(post, p, notes)
    projects = _projects(post, p, notes, most)
    experience = _experience(post, p, notes)
    said = lambda text: choices["rewrite"].get(text, text)
    education = _plain_items(post, p, notes, "education", "education", lambda r: r["title"] or r["place"] or r["notes"][:40])
    languages = _plain_items(post, p, notes, "languages", "language", lambda r: r["name"] or r["level"])

    work = [(projects, _section("Projects", entries=[
        _entry(x["row"]["name"], _show(x["row"]["link"]), text=said(x["row"]["summary"]), url=_url(x["row"]["link"])) for x in projects])),
        (experience, _section("Experience", entries=[
            _entry(x["row"]["title"], x["row"]["dates"], x["row"]["place"], bullets=[said(b) for b in _bullets(post, x["row"])]) for x in experience]))]
    if _years(p) >= 2:
        work.reverse()

    def strength(pair):
        scores = [x["score"] for x in pair[0]]
        return (max(scores, default=0), sum(scores))
    work.sort(key=strength, reverse=True)  # a tie keeps the order above
    middle = [section for items, section in work if items]
    school = _section("Education", entries=[_entry(e["title"], e["dates"], e["place"], e["notes"]) for e in education])
    middle.insert(min(1, len(middle)) if _years(p) < 2 else len(middle), school)
    spoken = _section("Languages", [", ".join(_spoken(x) for x in languages if x["name"])])
    sections = [_section("Summary", [_summary_source(p, choices)]), _section("Skills", lines=lines), *middle]
    title_words = job["title"] if job else ""
    named = [x["name"] for x in p["languages"] if x["name"]] + list(core.LANGUAGES)
    language_work = LANGUAGE_WORK.search(title_words) or any(core.has_term(n, title_words) for n in named)
    sections.insert(1 if language_work else len(sections), spoken)

    name = _name(p)
    title = " - ".join(x for x in (name, "CV", job["company"][:80] if job else "") if x)
    doc = {"title": title, "name": name, "headline": _headline(post, p, choices, experience),
           "contact": _contacts(p), "sections": [s for s in sections if s["paragraphs"] or s["lines"] or s["entries"]]}
    compare = skills.compare(job, {**p, "years_experience": _years(p)}) if job else None
    return {"doc": doc, "notes": {"kept": notes.kept, "left_out": notes.left_out, "compare": compare, "tips": _tips(post, p, compare)}}


# ---------- guard ----------


def _composed(text, pieces, sep):
    """True when text is some of the pieces joined by sep."""
    pieces = [x for x in set(pieces) if x]
    reach = {0}
    for i in range(len(text)):
        if i in reach:
            for piece in pieces:
                if text.startswith(piece, i):
                    end = i + len(piece)
                    if end == len(text):
                        return True
                    if text.startswith(sep, end):
                        reach.add(end + len(sep))
    return not text


def check_facts(doc, profile, choices=None):
    """Every string in the doc that can't be traced to the profile, the user's own edits or a fixed label.
    The title may end with a company name, which is only document metadata."""
    p, choices = _profile(profile), _choices(choices)
    bad = []

    def need(value, ok):
        if value != "" and not ok:
            bad.append(str(value))

    name = _name(p)
    base = " - ".join(x for x in (name, "CV") if x)
    need(doc.get("title", ""), doc.get("title") == base or str(doc.get("title")).startswith(base + " - "))
    need(doc.get("name", ""), doc.get("name") == name)
    need(doc.get("headline", ""), doc.get("headline") in ([choices["headline"]] if choices["headline"] is not None else [p["headline"]] + [r["title"] for r in p["experience"]]))
    contacts = _contacts(p)
    for c in doc.get("contact", []):
        match = next((x for x in contacts if x["text"] == c.get("text")), None)
        need(c.get("text", ""), match)
        need(c.get("url", ""), match and c.get("url") == match["url"])

    source, said = _summary_source(p, choices), lambda text: choices["rewrite"].get(text, text)
    records = {
        "Projects": [_entry(r["name"], _show(r["link"]), text=said(r["summary"]), url=_url(r["link"])) for r in p["projects"]],
        "Experience": [_entry(r["title"], r["dates"], r["place"], bullets=[said(b) for b in r["bullets"]]) for r in p["experience"]],
        "Education": [_entry(r["title"], r["dates"], r["place"], r["notes"]) for r in p["education"]],
    }
    categories = set(skills.CATEGORIES) | set(HEADINGS.values()) | {"Other", ""}
    named = [x for name in _pool(p) for x in (name, *skills.same(name))]
    for section in doc.get("sections", []):
        title = section.get("title", "")
        need(title, title in TITLES)
        for text in section.get("paragraphs", []):
            if title == "Summary":
                need(text, text == source)
            else:
                need(text, title == "Languages" and _composed(text, [_spoken(x) for x in p["languages"] if x["name"]], ", "))
        for line in section.get("lines", []):
            need(line.get("label", ""), line.get("label") in categories)
            need(line.get("text", ""), title == "Skills" and _composed(line.get("text", ""), named, ", "))
        for entry in section.get("entries", []):
            # All of an entry has to come from one record, so a date can't move to another employer.
            def wrong(record):
                out = [entry.get(k, "") for k in ("title", "side", "sub", "text", "url") if entry.get(k, "") not in ("", record[k])]
                return out + [b for b in entry.get("bullets", []) if b not in record["bullets"]]
            options = [wrong(r) for r in records.get(title, [])]
            everything = [entry.get(k, "") for k in ("title", "side", "sub", "text", "url")] + entry.get("bullets", [])
            bad.extend(str(v) for v in min(options, key=len, default=everything) if v != "")
    return bad


# ---------- file name ----------


def _ascii(text, limit):
    text = text.translate(str.maketrans({"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae", "œ": "oe"}))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "-".join(re.findall(r"[A-Za-z0-9]+", text))[:limit].strip("-")


def filename(job, profile, ext):
    p, job = _profile(profile), _job(job)
    ext = re.sub(r"[^A-Za-z0-9]", "", str(ext))[:5].lower() or "pdf"
    who = _ascii(_name(p), 40) or _ascii(f"{p['first_name']} {p['last_name']}", 40)
    company = _ascii(job["company"], 30) if job else ""
    stem = "-".join(x for x in (who, "CV", company) if x)
    return f"{stem[:79 - len(ext)].rstrip('-')}.{ext}"
