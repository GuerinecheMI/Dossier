import time
import unittest

from app import skills


def found(text):
    return set(skills.find_skills(text))


class Names(unittest.TestCase):
    def test_canonical_and_category(self):
        self.assertEqual(skills.canonical("js"), "JavaScript")
        self.assertEqual(skills.canonical("k8s"), "Kubernetes")
        self.assertEqual(skills.canonical("  Underwater basket weaving "), "Underwater basket weaving")
        self.assertEqual(skills.canonical("go"), "Go")
        self.assertEqual(skills.category("ESP32"), "Embedded & IoT")
        self.assertEqual(skills.category("nope"), "Other")
        self.assertGreater(len(skills._category), 400)
        for name in skills._category:
            self.assertIn(skills.category(name), skills.CATEGORIES)

    def test_same_names_are_one_skill_and_belong_to_one_group(self):
        seen = set()
        for group in skills._groups:
            self.assertGreater(len(group), 1, group)
            self.assertEqual(len({skills.canonical(x) for x in group}), 1, group)
            self.assertFalse(seen & {x.lower() for x in group}, group)
            seen |= {x.lower() for x in group}
            for name in group:
                self.assertEqual((skills.same(name), skills.spelled(name.upper())), (group, name))

    def test_different_things_have_different_meanings(self):
        self.assertEqual(skills.meaning(" JS "), skills.meaning("JavaScript"))
        for a, b in (("Kubernetes", "EKS"), ("Angular", "AngularJS"), ("Java", "JavaScript"), ("C", "C++"), ("C#", "C"), ("CI", "CI/CD"), ("ETL", "ELT")):
            self.assertNotEqual(skills.meaning(a), skills.meaning(b))

    def test_spellings_of_a_post(self):
        job = {"title": "Dev", "description": "About us\nWe love Rust and k8s.\n\nRequirements:\n- KUBERNETES, amazon web services (AWS), AWS"}
        self.assertEqual(skills.spellings(job), {"kubernetes": ["Kubernetes"], "aws": ["AWS", "Amazon Web Services"]})
        self.assertEqual(skills.spellings({}), {})

    def test_every_relation_names_a_known_skill(self):
        for left, rights in skills._direct.items():
            for name in [left] + rights:
                self.assertIn(name, skills._category)

    def test_related_is_directional(self):
        self.assertLessEqual({"Microcontrollers", "Embedded systems"}, skills.related("ESP32"))
        self.assertIn("Python", skills.related("flask"))
        self.assertNotIn("Flask", skills.related("Python"))
        self.assertNotIn("JavaScript", skills.related("Java"))


class Finding(unittest.TestCase):
    def test_counts_and_whole_terms(self):
        self.assertEqual(skills.find_skills("Python, python and Pythonic code"), {"Python": 2})
        self.assertEqual(found("C++, C#, .NET, Node.js and TCP/IP"), {"C++", "C#", ".NET", "Node.js", "TCP/IP"})
        self.assertEqual(found("Java and JavaScript"), {"Java", "JavaScript"})
        self.assertEqual(found("We use Git and GitHub"), {"Git", "GitHub"})
        self.assertEqual(found("See https://github.com/example"), set())

    def test_ambiguous_words_need_evidence(self):
        for text in ("Go to our site and go the extra mile", "We are a go-to-market team", "You will excel at this",
                     "Excel in a fast-paced team", "Our R&D group", "Series C, funded", "C-level meetings",
                     "A swift reply. Do not let things rust. Spring 2030 intake", "Express your interest",
                     "You have access to a word of advice", "Remote access, VPN" , "We value Unity and respect"):
            self.assertLessEqual(found(text), {"VPN"}, text)

    def test_ambiguous_words_with_evidence(self):
        self.assertEqual(found("Skills: C, Go, R, Python"), {"C", "Go", "R", "Python"})
        self.assertEqual(found("Python, Go and Rust"), {"Python", "Go", "Rust"})
        self.assertEqual(found("Golang or the Go language"), {"Go"})
        self.assertIn("C", found("Strong C/C++ knowledge"))
        self.assertIn("Excel", found("Advanced Excel required"))
        self.assertEqual(found("Word, Excel, PowerPoint"), {"Word", "Excel", "PowerPoint"})
        self.assertEqual(found("VoIP, SIP, RF"), {"VoIP", "SIP", "RF"})

    def test_networking_embedded_video(self):
        for text in ("Attend networking events", "Great professional networking opportunities",
                     "You will be embedded in the team", "Join a video call"):
            self.assertEqual(found(text), set(), text)
        self.assertEqual(found("Good knowledge of Linux and networking"), {"Linux", "Networking"})
        self.assertEqual(found("Embedded systems and video editing"), {"Embedded systems", "Video editing"})

    def test_languages_only_as_languages(self):
        self.assertEqual(found("Fluent in Arabic and English"), {"Arabic", "English"})
        self.assertEqual(found("- Arabic"), {"Arabic"})
        self.assertEqual(found("We sell to the German market and French companies"), set())
        self.assertEqual(found("Please polish the final report"), set())


POST = """About us
We build Kubernetes tools and love Rust.

Responsibilities
- Maintain Linux servers

Requirements:
- Python and BGP
- Docker is a plus

Nice to have
- Ansible

What we offer
- AWS training budget
"""


class Posts(unittest.TestCase):
    def test_sections(self):
        kinds = [k for k, _ in skills.sections(POST)]
        self.assertEqual(kinds, ["about", "duties", "required", "preferred", "benefits"])
        self.assertEqual(skills.sections("What youâll need\n- SQL")[0][0], "required")
        self.assertEqual(skills.sections(""), [])

    def test_read_post(self):
        got = skills.read_post({"title": "VoIP engineer", "description": POST})
        self.assertEqual(got["required"], ["VoIP", "Python", "BGP"])
        self.assertEqual(got["preferred"], ["Docker", "Ansible"])
        self.assertEqual(got["mentioned"], ["Linux"])

    def test_no_headings_uses_cues(self):
        text = "You must have Python. Flask is a plus. Our stack has Redis. We are an equal opportunity employer using Java."
        got = skills.read_post({"description": text.replace(". We are", ".\nWe are")})
        self.assertEqual(got, {"required": ["Python"], "preferred": ["Flask"], "mentioned": ["Redis"]})

    def test_employer_product_is_not_a_requirement(self):
        got = skills.read_post({"company": "Grafana Labs", "description": "Grafana makes dashboards."})
        self.assertNotIn("Grafana", got["mentioned"])


class Comparing(unittest.TestCase):
    def test_matched_related_missing(self):
        job = {"title": "", "description": "Requirements\n- Python\n- Embedded systems\n- Ansible"}
        out = skills.compare(job, {"skills": ["Flask"], "projects": [{"skills": ["ESP32"]}],
                                   "languages": [{"name": "Arabic"}]})
        self.assertEqual(out["matched"], [])
        self.assertEqual({(x["skill"], x["via"]) for x in out["related"]},
                         {("Python", "Flask"), ("Embedded systems", "ESP32")})
        self.assertEqual([x["skill"] for x in out["missing"]], ["Ansible"])
        self.assertEqual((out["required"], out["preferred"], out["percent"]), (3, 0, 33))

    def test_weights_and_synonyms(self):
        job = {"description": "Requirements\n- Kubernetes\nNice to have\n- Terraform"}
        out = skills.compare(job, {"skills": ["k8s"]})
        self.assertEqual(out["matched"], [{"skill": "Kubernetes", "level": "required", "via": "k8s"}])
        self.assertEqual(out["percent"], 75)

    def test_empty(self):
        for profile in ({}, {"skills": [], "projects": [{}], "experience": None, "languages": [{}]}):
            self.assertIsNone(skills.compare({}, profile)["percent"])


class Speed(unittest.TestCase):
    def test_typical_post(self):
        job = {"title": "Engineer", "description": (POST * 40)[:9000]}
        start = time.perf_counter()
        for _ in range(50):
            skills.compare(job, {"skills": ["Python", "Networking"]})
        self.assertLess((time.perf_counter() - start) / 50, 0.02)   # generous for slow machines; target is 5 ms

    def test_hostile_input(self):
        for piece in ("a-", "C, ", "Go ", "French x y z w ", " ", ".", "Python, and ", "\n", ": "):
            text = (piece * 60000)[:60000]
            start = time.perf_counter()
            skills.compare({"title": "x", "description": text}, {})
            self.assertLess(time.perf_counter() - start, 1, repr(piece))


if __name__ == "__main__":
    unittest.main()
