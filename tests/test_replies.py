"""Employers' replies, read from a pretend mailbox on this computer. Run with: python -m unittest discover tests"""
import re
import socketserver
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

from tests.test_dossier import PROFILE, make
from app import replies
from app.core import Refused
from app.db import Store
from app.server import App

USER, PASSWORD = "test@example.com", "abcd efgh"


def mail(sender, subject, text, days=1, more="", mid=None):
    when = format_datetime(datetime.now(timezone.utc) - timedelta(days=days))
    mid = mid or f"<{abs(hash((sender, subject, text)))}@example.com>"
    return f"From: {sender}\r\nTo: {USER}\r\nSubject: {subject}\r\nDate: {when}\r\nMessage-ID: {mid}\r\n{more}Content-Type: text/plain; charset=utf-8\r\n\r\n".encode() + text.encode()


class Talk(socketserver.StreamRequestHandler):
    """Just enough IMAP. It writes down every command, and refuses those that would change something."""

    def handle(self):
        box = self.server
        say = lambda x: self.wfile.write(x + b"\r\n")
        say(b"* OK ready")
        for line in self.rfile:
            tag, _, rest = line.decode().strip().partition(" ")
            box.heard.append(rest)
            word = rest.upper()
            if word.startswith("CAPABILITY"):
                say(b"* CAPABILITY IMAP4rev1")
            elif word.startswith("LOGIN"):
                if rest != f'LOGIN {USER} "{PASSWORD}"':
                    say(f"{tag} NO wrong".encode())
                    continue
            elif word.startswith("EXAMINE"):
                say(f"* {len(box.mails)} EXISTS".encode())
            elif word.startswith("UID SEARCH"):
                say(b"* SEARCH " + b" ".join(str(n + 1).encode() for n in range(len(box.mails))))
            elif word.startswith("UID FETCH"):
                for n in map(int, rest.split()[2].split(",")):
                    raw = box.mails[n - 1]
                    part, name = (raw.partition(b"\r\n\r\n")[0] + b"\r\n\r\n", "BODY[HEADER.FIELDS (FROM)]") if "HEADER" in rest else (raw, "BODY[]<0>")
                    self.wfile.write(f"* {n} FETCH (UID {n} {name} {{{len(part)}}}\r\n".encode() + part + b")\r\n")
            elif word.startswith("LOGOUT"):
                say(b"* BYE")
                say(f"{tag} OK".encode())
                return
            else:
                say(f"{tag} BAD".encode())
                continue
            say(f"{tag} OK done".encode())


class Mailbox(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name))
        self.addCleanup(self.store.con.close)
        self.store.put("profile", PROFILE)
        self.app = App(self.store, 0)
        self.ids = self.store.add_jobs([{**make(url=f"https://x.io/{c}", company=c, title=t), "source": "x", "posted": ""}
                                        for c, t in (("Zephandrix Devices", "Firmware Engineer"), ("Kestrivane", "Support Agent"), ("Brontalis", "Unsent Role"))], PROFILE)
        for i in self.ids[:2]:
            self.app.job_action("POST", i, "status", {"status": "applied"})
            self.store.run("UPDATE jobs SET applied_at='2020-01-01T00:00:00Z' WHERE id=?", (i,))
        self.box = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Talk)
        self.box.daemon_threads, self.box.mails, self.box.heard = True, [], []
        threading.Thread(target=self.box.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.box.server_close)
        self.addCleanup(self.box.shutdown)

    def call(self, method, what="", **body):
        return replies.api(self.app, method, "/api/replies" + ("/" + what if what else ""), body)

    def wait(self):
        for _ in range(400):
            if not getattr(self.app, "reading_mail", False):
                return self.call("GET")
            time.sleep(0.01)
        self.fail("still looking")

    def connect(self, *mails, password=PASSWORD):
        self.box.mails[:] = mails
        self.call("POST", "mailbox", user=USER, password=password, host="127.0.0.1", port=self.box.server_address[1])
        return self.wait()

    def test_keeps_only_answers_to_applications(self):
        got = self.connect(
            mail("Zephandrix Devices <no-reply@greenhouse.io>", "Your application", "Hi, we would like to invite you to an interview. Pick a time."),
            mail("Kestrivane <jobs@kestrivane.example.com>", "Your application for Support Agent", "Unfortunately, we have decided to move forward with other candidates."),
            mail("Brontalis <jobs@brontalis.example.com>", "Your application", "We would like to invite you to an interview."),  # never applied there
            mail("A friend <friend@example.com>", "Dinner on Friday", "Are you free? I have a new job offer to tell you about."),
            mail("Shop <news@shop.example.com>", "Big sale", "Everything must go", more="List-Unsubscribe: <https://shop.example.com>\r\n"))
        self.assertEqual(got["error"], "")
        self.assertEqual({(r["job"]["company"], r["kind"], r["to"]) for r in got["replies"]}, {("Zephandrix Devices", "interview", "interview"), ("Kestrivane", "rejected", "rejected")})
        self.assertEqual(got["unread"], 2)
        self.assertNotIn("Dinner", str(self.store.rows("SELECT * FROM replies")))
        self.assertEqual(self.app.need(self.ids[0])["status"], "applied")  # nothing moves by itself

    def test_only_reads(self):
        self.connect(mail("Kestrivane <jobs@kestrivane.example.com>", "Your application", "Thank you for applying."))
        self.assertTrue(any(x.startswith("EXAMINE") for x in self.box.heard))
        for x in self.box.heard:
            self.assertFalse(re.match(r"(SELECT|STORE|COPY|MOVE|EXPUNGE|APPEND|DELETE|UID (STORE|COPY|MOVE|EXPUNGE))", x, re.I), x)
            self.assertFalse(x.upper().startswith("UID FETCH") and "PEEK" not in x, x)

    def test_looking_twice_adds_nothing_twice(self):
        letter = mail("Kestrivane <jobs@kestrivane.example.com>", "Your application", "Thank you for applying.")
        first = self.connect(letter)["replies"]
        self.assertEqual(len(first), 1)
        self.call("POST", str(first[0]["id"]), hidden=True)
        self.call("POST", "look")
        self.assertEqual(self.wait()["replies"], [])
        self.assertNotIn("Thank you", str(self.store.rows("SELECT * FROM replies")))

    def test_change_what_it_says_and_mark_seen(self):
        r = self.connect(mail("Kestrivane <jobs@kestrivane.example.com>", "Your application", "Hello there."))["replies"][0]
        self.assertEqual((r["kind"], r["to"]), ("other", ""))
        self.call("POST", str(r["id"]), kind="offer")
        self.call("POST", "seen")
        got = self.call("GET")
        self.assertEqual((got["replies"][0]["to"], got["unread"]), ("offer", 0))

    def test_a_wrong_password_is_not_kept(self):
        with self.assertRaises(Refused):
            self.connect(password="wrong")
        self.assertEqual(self.call("GET")["user"], "")

    def test_a_password_that_stops_working_is_not_tried_again(self):
        self.connect()
        self.store.put("mailbox", {**self.store.get("mailbox"), "password": "changed", "at": "2020-01-01T00:00:00Z"})
        self.assertTrue(replies.due(self.app))
        replies.look(self.app)
        self.assertTrue(self.call("GET")["error"])
        self.assertFalse(replies.due(self.app))

    def test_refusals(self):
        for body in ({"user": "a@outlook.com", "password": "x"}, {"user": "a@unknown.example", "password": "x"}, {"user": "a@gmail.com", "password": ""}, {"user": "a@b.example", "password": "x", "host": "a b"}):
            with self.assertRaises(Refused):
                self.call("POST", "mailbox", **body)

    def test_the_password_never_leaves(self):
        self.connect(mail("Kestrivane <jobs@kestrivane.example.com>", "Your application", "Thank you for applying."))
        self.assertNotIn(PASSWORD, str(self.call("GET")))
        dump = str(self.store.dump())
        self.assertNotIn(PASSWORD, dump)
        self.assertNotIn("mailbox", dump)
        self.assertIn("Thank you for applying", dump)
        self.call("POST", "mailbox", user="")
        self.assertNotIn(PASSWORD, str(self.store.get("mailbox")))

    def test_the_practice_copy_never_connects(self):
        self.app.practice = True
        with self.assertRaises(Refused):
            self.connect()
        self.assertFalse(self.call("GET")["possible"])


class Says(unittest.TestCase):
    def test_kinds(self):
        for want, text in (
                ("interview", "We'd like to schedule a call with you next week."), ("interview", "Unfortunately I'm away on Monday. When are you free on Tuesday?"),
                ("rejected", "After careful review we have decided not to move forward with your application."), ("rejected", "The position has been filled."),
                ("rejected", "We chose to move forward with candidates whose experience fits better."), ("rejected", "We've decided to pursue other candidates."),
                ("rejected", "You have not been selected."), ("rejected", "We're not able to offer you a position."), ("interview", "We are going to move forward with your application. When are you available?"),
                ("rejected", "Malheureusement, votre candidature n'a pas été retenue."), ("offer", "We are delighted to offer you the position."),
                ("task", "Please complete the coding challenge by Sunday."), ("received", "Thank you for applying. If your profile fits, we will invite you to an interview."),
                ("received", "We have received your application. Unfortunately, only shortlisted candidates will be contacted."), ("other", "Could you send your address?")):
            self.assertEqual(replies.kind_of("Your application", text), want, text)

    def test_quotes_are_left_out(self):
        raw = mail("A <a@example.com>", "Re: hello", "Yes, that works.\r\n\r\nOn Mon, 1 Jan 2026 at 10:00, Test <t@example.com> wrote:\r\n> Unfortunately not")
        self.assertEqual(replies.read_body(raw), "Yes, that works.")

    def test_html_becomes_text(self):
        raw = mail("A <a@example.com>", "Hi", "<html><head><style>p{}</style></head><p>Hello <b>you</b></p><script>bad()</script></html>").replace(b"text/plain", b"text/html")
        self.assertEqual(replies.read_body(raw), "Hello you")


if __name__ == "__main__":
    unittest.main()
