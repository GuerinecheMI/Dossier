"""What a profile still lacks before anything may be sent with it, and a first text for its descriptions made without any AI."""
import re

NEEDED = {"full_name": lambda p: p.get("full_name"), "email": lambda p: re.fullmatch(r"\S+@\S+\.\S+", p.get("email") or ""), "phone": lambda p: p.get("phone"),
          "city": lambda p: p.get("city"), "country": lambda p: p.get("country"), "skills": lambda p: p.get("skills"),
          "work": lambda p: p.get("experience") or p.get("projects") or p.get("education")}
# Nearly every form asks these. A blank one is fine: the question then comes to the person each time.
ASKED = {**{k: lambda p, k=k: (p.get("facts") or {}).get(k) for k in ("work_in", "pay", "start", "adult")}, "languages": lambda p: p.get("languages")}


def gaps(profile):
    return {"needed": [k for k, has in NEEDED.items() if not has(profile)], "asked": [k for k, has in ASKED.items() if not has(profile)]}


def _and(names):
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)


def _low(title):
    """“Network intern” inside a sentence, but “IT assistant” as it is."""
    return title[0].lower() + title[1:] if title[1:2].islower() else title


def about(profile):
    """{"headline", "summary", "intro"} put together from the profile's own words. Plain, and nothing in it is new."""
    job = next((x for x in profile["experience"] if x["title"]), None)
    school = next((x for x in profile["education"] if x["title"]), None)
    made, skills = [x["name"] for x in profile["projects"] if x["name"]][:2], profile["skills"][:5]
    at = f" at {job['place']}" if job and job["place"] else ""
    said = [f"{job['title']}{at}" if job else school["title"] if school else "", f"Projects include {_and(made)}" if made else "", f"Works with {_and(skills)}" if skills else ""]
    if job:
        intro = f"I've worked as {'an' if job['title'][0].lower() in 'aeio' else 'a'} {_low(job['title'])}{at}"
    else:
        intro = f"I made {_and(made)}" if made else f"I work with {_and(skills[:3])}" if skills else ""
    return {"headline": (job or school or {}).get("title", ""), "summary": "".join(x + ". " for x in said if x).strip(), "intro": intro}
