"""What the interface expects from the server, beyond the routes in test_desk.py."""
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.db import Store  # noqa: E402
from app.server import make_server  # noqa: E402


class Busy(unittest.TestCase):
    def test_many_files_at_once_are_not_refused(self):
        """The page asks for some 30 files together, and there may be several tabs."""
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder)
            server = make_server(store, 0)  # nobody answers yet, so every connection has to wait in line
            open_, refused = [], 0
            try:
                for _ in range(60):
                    s = socket.socket()
                    s.settimeout(.2)
                    try:
                        s.connect(server.server_address)
                    except OSError:
                        refused += 1
                    open_.append(s)
            finally:
                for s in open_:
                    s.close()
                server.server_close()
                store.con.close()
            self.assertEqual(refused, 0)


class Logo(unittest.TestCase):
    def test_a_job_has_the_same_logo_as_its_row(self):
        from tests import demo
        server, address = demo.start()
        try:
            store = server.app.store
            for row in store.folder_jobs("all")[:40]:
                self.assertEqual(server.app.view(row["id"])["logo"], row["logo"])
        finally:
            demo.stop(server) if hasattr(demo, "stop") else (server.shutdown(), server.server_close(), server.app.store.con.close())


class Quiet(unittest.TestCase):
    def test_fetching_logos_does_not_hold_up_the_app(self):
        """On a slow disk every commit takes a fifth of a second, so 60 logos can't have one each."""
        from unittest import mock
        from app import logos
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder)
            shelf = logos.Logos(store)
            shelf.note([{"company": f"Example {i}", "url": "https://example.com/1", "logo": f"https://example.com/{i}.png"} for i in range(60)])
            commits = []
            store.con.set_trace_callback(lambda sql: commits.append(sql) if sql.startswith("COMMIT") else None)

            def image(self, url, end, kind=None):
                return url, url.encode(), "png"
            with mock.patch.object(logos.Logos, "_image", image):
                self.assertEqual(shelf.fill(), 60)
            store.con.set_trace_callback(None)
            self.assertLessEqual(len(commits), 5)
            self.assertEqual(store.rows("SELECT COUNT(*) n FROM logos WHERE name<>''")[0]["n"], 60)
            store.con.close()


class Files(unittest.TestCase):
    def test_nothing_is_loaded_from_outside_or_written_inline(self):
        page = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, r"<style|style=|\son\w+=|<script>|https?://")
        for f in (ROOT / "static").rglob("*.*"):
            if f.suffix in (".js", ".css"):
                text = f.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"@import|url\(\s*['\"]?https?:|\binnerHTML\b|\bouterHTML\b|insertAdjacentHTML|document\.write|\beval\(", f.name)
                for link in re.findall(r"from \"(\.[^\"]+)\"|import\(\"(\.[^\"]+)\"\)", text):
                    self.assertTrue((f.parent / (link[0] or link[1])).resolve().is_file(), f"{f.name} asks for {link}")
        for path in re.findall(r"(?:src|href)=\"(/[^\"]+)\"", page):
            self.assertTrue((ROOT / ("extension" if path.startswith("/cv/") else "static") / path[1:]).is_file(), path)

    def test_the_cv_maker_is_served_and_nothing_else_of_the_extension(self):
        from app import desk
        for name in ("maker.js", "maker.css", "pdf.js"):
            self.assertEqual(desk.static_file("/cv/" + name)[0], (ROOT / "extension" / "cv" / name).read_bytes())
        for path in ("/cv/../popup.js", "/cv/nothing.js", "/background.js", "/cv.js", "/extension/cv.js", "/cv/a/b.js"):
            self.assertIsNone(desk.static_file(path), path)
        for f in (ROOT / "extension" / "cv").glob("*.js"):
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"\binnerHTML\b|\bouterHTML\b|insertAdjacentHTML|document\.write|\beval\(", f.name)


class Readers(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_cv_maker(self):
        done = subprocess.run(["node", "--test", "tests/cv/cv.test.mjs"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=100)
        self.assertEqual(done.returncode, 0, done.stdout[-3000:])


class CvPage(unittest.TestCase):
    def test_the_extension_reads_and_saves_the_profile_only_when_paired(self):
        from app.server import App, Problem
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder)
            app = App(store, 0)
            self.assertEqual(app.ext("GET", "/api/ext/profile", {})["full_name"], "")
            app.ext("PUT", "/api/ext/profile", {**app.profile, "full_name": "Lina Benali"})
            self.assertEqual(app.profile["full_name"], "Lina Benali")
            for bad in ({}, {"full_name": "X"}):  # half a profile must not wipe the rest
                with self.assertRaises(Problem):
                    app.ext("PUT", "/api/ext/profile", bad)
            self.assertEqual(app.profile["full_name"], "Lina Benali")
            if app.rescoring:
                app.rescoring.join(10)
            store.con.close()


if __name__ == "__main__":
    unittest.main()
