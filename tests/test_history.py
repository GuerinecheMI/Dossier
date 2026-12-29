"""Education and past jobs in a form, addresses, dates and codes. Invented people only."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import apply, history  # noqa: E402
from app.server import clean_profile  # noqa: E402

PROFILE = clean_profile({
    "full_name": "Test Person", "first_name": "Test", "last_name": "Person", "email": "t@example.com", "phone": "+213 555 00 00 00", "city": "Algiers", "country": "Algeria",
    "street": "1 Sample Street", "postcode": "16000", "region": "Algiers",
    "experience": [{"title": "Lab assistant", "place": "Sample Labs", "dates": "Sep 2025 to Present", "bullets": ["Set up switches", "Wrote guides"]},
                   {"title": "Technician", "place": "Example Telecom", "dates": "Jul 2024 to Sep 2024"}],
    "education": [{"title": "CCNA", "place": "Cisco", "dates": "2025"},
                  {"title": "BSc in Computer Science", "place": "University of Example", "dates": "2021 to 2024"}]})
MONTHS = list(history.LONG)


def f(i, label, type="text", options=None, required=True, **k):
    return {"id": i, "label": label, "type": type, "required": required, "options": options or [], **k}


def plan(*fields, answers=(), profile=PROFILE, **k):
    return apply.plan_form(list(fields), profile, [{"question": q, "answer": a} for q, a in answers], "Hello", {"title": "Engineer", "company": "Acme"}, None, **k)


def assist(*fields, profile=PROFILE):
    return apply.assist_form(list(fields), profile, [], "Hello", {"title": "Engineer", "company": "Acme"}, None)


def job(n):
    return [f(f"c{n}", "Company name"), f(f"t{n}", "Title"), f(f"sm{n}", "Start date month", "select", MONTHS), f(f"sy{n}", "Start date year", "number"),
            f(f"em{n}", "End date month", "select", MONTHS), f(f"ey{n}", "End date year", "number"), f(f"now{n}", "I currently work here", "checkbox", required=False)]


class Blocks(unittest.TestCase):
    def test_a_school(self):
        got = plan(f("s", "School"), f("d", "Degree", "select", ["High School", "Bachelor's Degree", "Master's Degree"]), f("m", "Discipline"),
                   f("a", "Start date year"), f("b", "End date year"))
        self.assertEqual(got["values"], {"s": "University of Example", "d": "Bachelor's Degree", "m": "Computer Science", "a": "2021", "b": "2024"})
        self.assertEqual(got["questions"], [])

    def test_two_jobs_each_get_their_own(self):
        got = plan(*job(0), *job(1))["values"]
        self.assertEqual([got[k] for k in ("c0", "t0", "sm0", "sy0", "now0")], ["Sample Labs", "Lab assistant", "September", "2025", "Yes"])
        self.assertEqual([got[k] for k in ("c1", "t1", "sm1", "sy1", "em1", "ey1")], ["Example Telecom", "Technician", "July", "2024", "September", "2024"])
        self.assertFalse({"em0", "ey0", "now1"} & set(got))

    def test_a_third_job_is_asked_about_by_number(self):
        got = plan(*job(0), *job(1), *job(2))
        self.assertIn("Company name (past job 3)", [q["question"] for q in got["questions"]])
        self.assertNotIn("c2", got["values"])

    def test_only_the_new_field_is_sent_but_the_page_shows_its_place(self):
        new = f("c1", "Company name")
        self.assertEqual(plan(new, around=[*job(0), *job(1)])["values"], {"c1": "Example Telecom"})

    def test_look_alikes_are_left_alone(self):
        for fields in ([f("a", "Company"), f("b", "Title"), f("c", "Phone")],                      # a reference
                       [f("a", "University"), f("b", "Start date")],                              # when the person could start
                       [f("a", "Current company"), f("b", "Current title")], [f("a", "Start date"), f("b", "End date")]):
            self.assertEqual(history.places(fields), {}, fields)
        self.assertEqual(plan(f("s", "School"), f("d", "Degree"), f("c", "City"))["values"]["c"], "Algiers")

    def test_the_place_of_a_job_is_not_where_the_person_lives(self):
        fields = [f("c", "Company"), f("t", "Job title"), f("l", "Location"), f("a", "From"), f("b", "To")]
        self.assertNotIn("l", plan(*fields)["values"])
        self.assertNotIn("l", assist(*fields)["guesses"])

    def test_a_certificate_is_not_a_school(self):
        self.assertEqual([x["place"] for x in history.rows("education", PROFILE)], ["University of Example"])

    def test_what_the_person_said_about_a_list_to_search_comes_first(self):
        fields = [f("s", "School", "combobox"), f("d", "Degree")]
        self.assertEqual(plan(*fields, answers=[("School", "Other")])["values"]["s"], "Other")

    def test_a_long_list_of_schools_is_searched(self):
        some = [f"College {n}" for n in range(100)]
        field = {"id": "s", "type": "combobox", "label": "School", "options": some}
        at = history.places([field, {"id": "d", "type": "combobox", "label": "Degree"}])["s"]
        profile = {"education": [{"title": "BSc Physics", "place": "Sample University", "dates": "2018 to 2021"}]}
        self.assertEqual(history.answer(at, field, profile, guess=True), "Sample University")
        self.assertIsNone(history.answer(at, field, profile), "nobody would look")
        self.assertIsNone(history.answer(at, {**field, "options": some[:20]}, profile, guess=True), "a short list is all there is")

    def test_an_unclear_degree_is_asked(self):
        self.assertIsNone(history._degree("BSc in Physics", ["Bachelor of Fine Arts", "Bachelor of Law"]))
        self.assertIsNone(history._degree("Bachelor in Physics", ["Bachelor of Law", "Master of Law"]))
        self.assertEqual(history._degree("BSc in Physics", ["Bachelor of Arts", "Bachelor of Science"]), "Bachelor of Science")
        self.assertIsNone(history._degree("State engineer", ["Bachelor's", "Master's"]))


class Dates(unittest.TestCase):
    def test_reading(self):
        for text, want in {"Jul 2024 to Sep 2025": ((2024, 7), (2025, 9)), "2021 - 2024": ((2021, None), (2024, None)), "2021-2024": ((2021, None), (2024, None)),
                           "03/2020 – Present": ((2020, 3), "now"), "2020-03 to 2021-04": ((2020, 3), (2021, 4)), "juil. 2022 to août 2023": ((2022, 7), (2023, 8)),
                           "2025": (None, None), "": (None, None), "since 2020": (None, None), "2024 to 2021": (None, None)}.items():
            self.assertEqual(history.points(text), want, text)

    def test_a_missing_day_is_never_made_up_unseen(self):
        fields = [f("c", "Company"), f("t", "Title"), f("a", "Start date", "date"), f("b", "End date", format="MM/DD/YYYY")]
        two = dict(PROFILE, experience=PROFILE["experience"][1:])
        self.assertFalse({"a", "b"} & set(plan(*fields, profile=two)["values"]))
        got = assist(*fields, profile=two)["guesses"]
        self.assertEqual((got["a"], got["b"]), ("2024-07-01", "09/01/2024"))

    def test_layouts(self):
        for layout, want in {"DD/MM/YYYY": "09/02/2026", "MM-DD-YYYY": "02-09-2026", "YYYY.MM.DD": "2026.02.09", "TT.MM.JJJJ": "09.02.2026", "MM/YY": "02/26", "jj/mm/aaaa": "09/02/2026", "": "2026-02-09"}.items():
            self.assertEqual(apply.typed("2026-02-09", "text", layout), want, layout)
        self.assertEqual(apply.typed("2026-02-09", "month"), "2026-02")

    def test_a_text_box_without_a_layout(self):
        got = plan(f("c", "Company"), f("t", "Title"), f("a", "From"), f("b", "To"), profile=dict(PROFILE, experience=PROFILE["experience"][1:]))["values"]
        self.assertEqual((got["a"], got["b"]), ("Jul 2024", "Sep 2024"))


class Address(unittest.TestCase):
    def test_whole_or_in_parts(self):
        self.assertEqual(plan(f("a", "Address"))["values"], {"a": "1 Sample Street, 16000 Algiers, Algiers, Algeria"})
        self.assertEqual(plan(f("a", "Address"), f("z", "ZIP / Postal code"), f("s", "State/Province"))["values"], {"a": "1 Sample Street", "z": "16000", "s": "Algiers"})
        self.assertEqual(plan(f("a", "IP address"), f("b", "Company address"))["values"], {})
        self.assertEqual([q["question"] for q in plan(f("a", "Street address"), profile=dict(PROFILE, street=""))["questions"]], ["Street address"])

    def test_other_names_for_the_same_place(self):
        usa = dict(PROFILE, country="United States", region="TX")
        self.assertEqual(plan(f("c", "Country", "select", ["United States Minor Outlying Islands", "USA", "Mexico"]), f("s", "State", "select", ["Texas", "Utah"]), profile=usa)["values"], {"c": "USA", "s": "Texas"})
        self.assertEqual(plan(f("s", "State", "select", ["Texas", "Utah"]), profile=dict(usa, country="India"))["values"], {})

    def test_the_code_of_a_phone_number(self):
        options = ["Albania (+355)", "Algeria (+213)", "Canada (+1)", "United States (+1)"]
        self.assertEqual(plan(f("p", "Country code", "select", options))["values"], {"p": "Algeria (+213)"})
        self.assertEqual(apply.dial_code("+1 555 0100", "Canada", options), "Canada (+1)")
        self.assertIsNone(apply.dial_code("+1 555 0100", "France", options))
        self.assertIsNone(apply.dial_code("0555", "Algeria", options))


class Words(unittest.TestCase):
    def test_short_forms_are_the_same_question(self):
        self.assertTrue(apply.same_question("How many yrs of Python exp?", "How many years of Python experience?"))
        self.assertTrue(apply.same_question("Terms & travel", "Terms and travel"))
        self.assertFalse(apply.same_question("Years of Python experience", "Years of Java experience"))


if __name__ == "__main__":
    unittest.main()
