"""Pay and hours read from a post. Run with: python -m unittest discover tests"""
import unittest

from tests.test_dossier import make
from app import terms


def pay(text):
    return terms.pay(make(description=text, location="Remote"))


def hours(text, place="Remote"):
    return terms.hours(make(description=text, location=place))


class Pay(unittest.TestCase):
    def test_a_year_becomes_an_hour(self):
        got = pay("The salary range is $83,200 - $104,000 per year.")
        self.assertEqual((got["low"], got["high"], got["currency"], got["period"], got["hour"]), (83200, 104000, "USD", "year", [40, 50]))

    def test_an_hour_stays(self):
        self.assertEqual(pay("Pay: $25 to $30 per hour")["hour"], [25, 30])

    def test_other_money_is_not_pay(self):
        for text in ("We raised $40,000,000 last year.", "You get a $100 monthly internet allowance.", "We manage $5,000 in ads per month for clients.", "Come and work with us."):
            self.assertIsNone(pay(text), text)


class Hours(unittest.TestCase):
    def zones(self, got):
        return [z["zone"] for z in got["zones"]]

    def test_overlap(self):
        got = hours("Overlap of at least 4 hours with EST required")
        self.assertEqual((got["from"], got["needs"], self.zones(got)), ("post", 4, ["America/New_York"]))

    def test_band(self):
        self.assertEqual(hours("Work within UTC-5 to UTC+1 time zones")["band"], [-5, 1])

    def test_window(self):
        got = hours("Core hours are 9am-5pm PT")
        self.assertEqual((got["window"], self.zones(got)), ([540, 1020], ["America/Los_Angeles"]))
        self.assertEqual(self.zones(hours("You must be online from 14:00 UTC to 18:00 UTC (10:00-14:00 ET)")), [0])

    def test_difference(self):
        got = hours("Time zone: CET ±3 hours")
        self.assertEqual((got["give"], self.zones(got)), (3, ["Europe/Paris"]))

    def test_the_place_when_the_post_is_silent(self):
        got = hours("Apply by 5pm EST", "Remote, Germany")
        self.assertEqual((got["from"], self.zones(got)), ("place", ["Europe/Berlin"]))

    def test_nothing_to_say(self):
        for text, place in (("Hello", "Worldwide"), ("ET is a movie", "Remote"), ("Core hours are 9am-5pm PT", "Paris, France (on-site)")):
            self.assertIsNone(hours(text, place), text)


if __name__ == "__main__":
    unittest.main()
