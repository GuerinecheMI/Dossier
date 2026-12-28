"""Company logos, without network. Run with: python -m unittest discover tests"""
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import logos  # noqa: E402
from app.db import Store  # noqa: E402
from app.logos import Logos, Refused, company_key, find_logos, is_public, measure  # noqa: E402

CDN = "https://cdn.example/"
ASHBY = "https://app.ashbyhq.com/api/images/"


def png(w=64, h=64, extra=b""):
    return b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + w.to_bytes(4, "big") + h.to_bytes(4, "big") + b"\x08\x06\0\0\0" + b"\0" * 20 + extra


def job(company, logo="", url="https://x.example/1", title="T"):
    return {"title": title + company, "company": company, "url": url, "logo": logo}


class Pure(unittest.TestCase):
    def test_company_key(self):
        for name, key in {"  Acme   Labs, Inc. ": "acme labs", "ACME GmbH": "acme", "Acme Corp Ltd": "acme", "Inc": "inc", "Limited": "limited",
                          "Income": "income", "": "", None: "", "Zinc": "zinc", ", Inc": ", inc"}.items():
            self.assertEqual(company_key(name), key)

    def test_measure(self):
        jpg = b"\xff\xd8\xff\xe0\0\x10" + b"\0" * 14 + b"\xff\xc2\0\x11\x08" + (50).to_bytes(2, "big") + (90).to_bytes(2, "big") + b"\0" * 20
        riff = b"RIFF\0\0\0\0WEBP"
        vp8x = riff + b"VP8X" + b"\0" * 8 + (99).to_bytes(3, "little") + (49).to_bytes(3, "little")
        vp8l = riff + b"VP8L\0\0\0\0\x2f" + (99 | 49 << 14).to_bytes(4, "little") + b"\0" * 9
        vp8 = riff + b"VP8 " + b"\0" * 7 + b"\x9d\x01\x2a" + (100).to_bytes(2, "little") + (50).to_bytes(2, "little")
        gif = b"GIF89a" + (30).to_bytes(2, "little") + (40).to_bytes(2, "little") + b"\0" * 30
        for data, want in ((png(64, 32), ("png", 64, 32)), (jpg, ("jpg", 90, 50)), (gif, ("gif", 30, 40)),
                           (vp8x, ("webp", 100, 50)), (vp8l, ("webp", 100, 50)), (vp8, ("webp", 100, 50))):
            self.assertEqual(measure(data), want)
        for bad in (b"", b"<svg xmlns='http://www.w3.org/2000/svg'>" + b" " * 50, b"<html>" + b" " * 50, png(23, 64), png(4097, 4097),
                    png(601, 100), b"\xff\xd8\xff" + b"\0" * 50, riff + b"JUNK" + b"\0" * 30, b"\xff\xd8" + b"\xff" * 50):
            with self.assertRaises(Refused):
                measure(bad)

    def test_only_public_addresses(self):
        for a in ("127.0.0.1", "10.0.0.1", "192.168.1.1", "172.16.0.1", "169.254.169.254", "0.0.0.0", "100.64.0.1", "224.0.0.1", "::1", "fe80::1",
                  "fe80::1%4", "fc00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::", "::"):
            self.assertFalse(is_public(a), a)
        for a in ("1.1.1.1", "2606:4700::1111", "::ffff:1.1.1.1", "64:ff9b::101:101"):
            self.assertTrue(is_public(a), a)

    def test_addresses_refused_before_any_connection(self):
        with mock.patch.object(logos, "_connect", side_effect=AssertionError):
            for url in ("http://a.example/x.png", "file:///c:/x", "https://a.example:8765/x", "https://u:p@a.example/x", "https:///x", "https://a.example:x/",
                        "https://logo.clearbit.com/acme.com", "https://www.google.com/s2/favicons?domain=x", "https://a..b/x"):
                with self.assertRaises(Refused, msg=url):
                    logos.download(url)

    def test_private_name_is_never_connected(self):
        answer = [(2, 1, 6, "", ("1.1.1.1", 443)), (2, 1, 6, "", ("127.0.0.1", 443))]
        with mock.patch.object(socket, "getaddrinfo", return_value=answer), mock.patch.object(socket, "create_connection") as con:
            with self.assertRaises(Refused):
                logos.download("https://sneaky.example/x.png")
            con.assert_not_called()

    def test_find_logos(self):
        page = ('<meta property="og:image" content="%sorg-theme-social/1/a.png"><script>{"logoWordmarkImageUrl":"%s/w.png","logoSquareImageUrl":'
                '"https:\\/\\/app.ashbyhq.com\\/api\\/images\\/s.png","companyLogo":"https://acme.example/logo.png"}</script>' % (ASHBY, ASHBY[:-1]))
        self.assertEqual(find_logos(page, "https://jobs.ashbyhq.com/a", "ashby"),
                         [(ASHBY + "s.png", 0), (ASHBY + "w.png", 1), (ASHBY + "org-theme-social/1/a.png", 2)])
        s3 = "https://lever-client-logos.s3.us-west-2.amazonaws.com/a.png?x=1&y=2"
        page = f'<a class="main-header-logo" href="/"><img src="{s3.replace("&", "&amp;")}"></a><img src="https://jobs.lever.co/img/lever-logo-full.svg" alt="Lever logo">'
        self.assertEqual(find_logos(page, "https://jobs.lever.co/a", "lever"), [(s3, 1)])
        gh = "https://s2-recruiting.cdn.greenhouse.io/external_greenhouse_job_boards/logos/400/1/original/Clever-logo.png?16"
        page = f'<meta property="og:image" content="{gh}"/><a class="logo"><img src="{gh}"/></a><script>"logo":{{"href":"https://acme.example/","url":"{gh}"}}</script>'
        self.assertEqual(find_logos(page, "https://job-boards.greenhouse.io/a", "greenhouse"), [(gh, 1)])

    def test_european_greenhouse(self):
        self.assertEqual(logos.board_of("https://job-boards.eu.greenhouse.io/acme/jobs/1"), ("greenhouse_eu", "acme"))
        self.assertEqual(logos.board_of("https://boards.greenhouse.io/acme/jobs/1"), ("greenhouse", "acme"))
        self.assertIsNone(logos.board_of("https://acme.example/"))


class Wire(unittest.TestCase):
    """Real sockets to a small server on this computer, in place of the checked connection."""
    def serve(self, *answers):
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)

        def run():
            for answer in answers:
                try:
                    con = server.accept()[0]
                except OSError:
                    return
                with con:
                    try:
                        con.recv(65536)
                        for piece in answer:
                            con.sendall(piece)
                    except OSError:
                        pass
        threading.Thread(target=run, daemon=True).start()
        patch = mock.patch.object(logos, "_connect", lambda host, seconds: self.asked.append(host) or socket.create_connection(server.getsockname()))
        self.asked = []
        patch.start()
        self.addCleanup(patch.stop)

    def test_redirects(self):
        self.serve([b"HTTP/1.1 302 X\r\nLocation: https://b.example/y\r\n\r\n"], [b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nabc"],
                   [b"HTTP/1.1 302 X\r\nLocation: http://b.example/y\r\n\r\n"], [b"HTTP/1.1 302 X\r\nLocation: https://b.example/y\r\n\r\n"])
        self.assertEqual(logos.download("https://a.example/x"), ("https://b.example/y", b"abc"))
        with self.assertRaises(Refused):
            logos.download("https://a.example/x")
        with self.assertRaises(Refused):
            logos.download("https://a.example/x", lambda u: "a.example" in u)
        self.assertEqual(self.asked, ["a.example", "b.example", "a.example", "a.example"])

    def test_too_large_short_or_missing(self):
        self.serve([b"HTTP/1.1 200 OK\r\nContent-Length: 1500001\r\n\r\n"], [b"HTTP/1.1 200 OK\r\n\r\n", b"x" * 1_500_001],
                   [b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nabc"], [b"HTTP/1.1 404 No\r\n\r\n"])
        for problem in (Refused, Refused, TimeoutError, Refused):
            with self.assertRaises(problem):
                logos.download("https://a.example/x")

    def test_a_dripping_site_is_cut_off(self):
        def drip():
            yield b"HTTP/1.1 200 OK\r\n\r\n"
            for _ in range(60):
                time.sleep(0.05)
                yield b"x"
        self.serve(drip())
        start = time.monotonic()
        with self.assertRaises(Exception):
            logos.download("https://a.example/x", seconds=0.4)
        self.assertLess(time.monotonic() - start, 1.5)


class Cache(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(folder.name)
        self.addCleanup(self.store.con.close)
        self.logos, self.web, self.asked = Logos(self.store), {}, []

        def download(url, allowed=None, seconds=10):
            free = []
            t = threading.Thread(target=lambda: free.append(self.store.lock.acquire(timeout=1)) or self.store.lock.release())
            t.start()
            t.join()
            self.assertEqual(free, [True], "the store was locked during a download")
            self.asked.append(url)
            if allowed and not allowed(url):
                raise Refused("Leaves the job site")
            answer = self.web.get(url, Refused("Answered 404"))
            if isinstance(answer, Exception):
                raise answer
            return url, answer
        for p in (mock.patch.object(logos, "download", download), mock.patch.dict(logos.GAPS, page=0, image=0)):
            p.start()
            self.addCleanup(p.stop)

    def row(self, company):
        return self.store.rows("SELECT * FROM logos WHERE company=?", (company,))[0]

    def test_note_fill_file_clear(self):
        self.web[CDN + "a.png"] = png()
        self.logos.note([job("Acme Inc", CDN + "a.png"), job("Acme", CDN + "b.png"), job("None"), job("Bad", "http://x/a.png"), {"title": "x"}])
        self.assertEqual(self.logos.fill(), 1)
        name = self.row("acme")["name"]
        self.assertRegex(name, r"^[0-9a-f]{20}\.png$")
        self.assertEqual(self.logos.file(name), (png(), "image/png"))
        self.assertEqual(self.store.rows("SELECT company_key('ACME Ltd') k")[0]["k"], "acme")
        self.logos.note([job("ACME", CDN + "other.png")])
        self.assertEqual((self.logos.fill(), self.row("acme")["url"], self.asked), (0, CDN + "a.png", [CDN + "a.png"]))
        for bad in ("../dossier.db", "..\\dossier.db", name + "\n", name.upper(), "a.png", "", None, "0" * 20 + ".svg", "0" * 20 + ".png"):
            self.assertIsNone(self.logos.file(bad))
        self.logos.clear()
        self.assertEqual((self.store.rows("SELECT * FROM logos"), list(self.logos.folder.iterdir()), self.logos.file(name)), ([], [], None))

    def test_failed_ones_wait(self):
        self.logos.note([job("Acme", CDN + "a.png")])
        self.assertEqual((self.logos.fill(), self.logos.fill(), len(self.asked)), (0, 0, 1))
        self.logos.note([job("Acme", CDN + "b.png")])
        self.logos.fill()
        self.assertEqual(len(self.asked), 1)
        self.store.run("UPDATE logos SET tried_at='2020-01-01T00:00:00Z'")
        self.web[CDN + "b.png"] = png()
        self.logos.note([job("Acme", CDN + "b.png")])
        self.assertEqual(self.logos.fill(), 1)

    def test_offline_is_not_a_failure(self):
        self.web[CDN + "a.png"] = socket.gaierror("offline")
        self.logos.note([job("Acme", CDN + "a.png")])
        self.logos.fill()
        self.assertEqual(self.row("acme")["tried_at"], "")

    def test_a_lost_file_is_read_again(self):
        self.web[CDN + "a.png"] = png()
        self.logos.note([job("Acme", CDN + "a.png")])
        self.logos.fill()
        (self.logos.folder / self.row("acme")["name"]).unlink()
        self.assertEqual(self.logos.fill(), 1)

    def test_careers_page_is_read_once_and_square_wins(self):
        board = "https://jobs.ashbyhq.com/acme"
        self.web[board] = f'{{"logoWordmarkImageUrl":"{ASHBY}w.png"}}<meta property="og:image" content="{ASHBY}social.png">'.encode()
        self.web[ASHBY + "w.png"], self.web[ASHBY + "social.png"] = png(300, 60), png(200, 200)
        self.store.add_jobs([job("Acme", url=board + "/1", title="A"), job("Acme Labs", url=board + "/2"), job("Elsewhere", url="https://acme.example/jobs")], {})
        self.assertEqual(self.logos.fill(), 2)
        self.assertEqual(self.row("acme labs")["url"], ASHBY + "social.png")
        self.assertEqual(sorted(self.asked), sorted([board, ASHBY + "w.png", ASHBY + "social.png"]))
        self.web[ASHBY + "social.png"] = png(200, 105)  # a wide sharing picture loses to a real logo
        self.logos.clear()
        self.logos.fill()
        self.assertEqual(self.row("acme")["url"], ASHBY + "w.png")

    def test_page_without_logo_waits_until_a_feed_gives_one(self):
        self.store.add_jobs([job("Acme", url="https://jobs.lever.co/acme/1")], {})
        self.web["https://jobs.lever.co/acme"] = b'<img class="logo" src="https://acme.example/logo.png">'
        self.logos.fill()
        self.logos.fill()
        self.assertEqual(self.asked, ["https://jobs.lever.co/acme"])
        self.web[CDN + "a.png"] = png()
        self.logos.note([job("Acme", CDN + "a.png")])
        self.assertEqual(self.logos.fill(), 1)

    def test_clear_during_a_run_wins(self):
        real = logos.download

        def slow(*a, **k):
            self.logos.clear()
            return real(*a, **k)
        self.web[CDN + "a.png"] = png()
        self.logos.note([job("Acme", CDN + "a.png")])
        with mock.patch.object(logos, "download", slow):
            self.logos.fill()
        self.assertEqual(self.store.rows("SELECT * FROM logos"), [])

    def test_time_is_kept_and_nothing_raises(self):
        self.logos.note([job(str(i), f"{CDN}{i}.png") for i in range(50)])
        with mock.patch.dict(logos.GAPS, image=0.1):
            start = time.monotonic()
            self.logos.fill(seconds=0.35)
        self.assertLess(time.monotonic() - start, 1.5)
        self.assertLess(len(self.asked), 6)
        self.assertGreater(len(self.store.rows("SELECT 1 FROM logos WHERE tried_at=''")), 40)
        with mock.patch.object(self.logos, "_plan", side_effect=OSError):
            self.assertEqual(self.logos.fill(), 0)


if __name__ == "__main__":
    unittest.main()
