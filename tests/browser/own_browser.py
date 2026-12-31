"""The app's own browser, for real: python dossier.py starts Chrome or Edge by itself and applies on sample forms.

    python tests/browser/own_browser.py [path of a browser]

The person, the jobs and the companies are made up. The browser is told that every site is a small server on this
computer, which serves the forms in tests/forms, so nothing can reach a real employer. It needs the openssl command.
"""
import base64
import http.client
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from app import browser  # noqa: E402

FORMS = {"job-boards.greenhouse.io": "greenhouse", "jobs.lever.co": "lever", "jobs.ashbyhq.com": "ashby", "careers.sample.test": "careers", "apply.workable.com": "workable", "careers.components.test": "components"}
REPLIES = (("why do you want", "I like networks."), ("team", "Networks"), ("what would you want", "I like networks."), ("sponsorship", "No"), ("language skill", "Arabic (ARA)"), ("languages", "Arabic"), ("legally authorized", "Yes"),
           ("european hours", "Yes"), ("remotely before", "Yes"), ("consent", "Yes"), ("years have you worked", "2"), ("level", "Junior"), ("hours a week", "Up to 20"),
           ("university", "Other - School Not Listed"), ("working from", "Algiers, Algeria"))
PERSON = {"first_name": "Amina", "last_name": "Test", "full_name": "Amina Test", "email": "amina@example.test", "phone": "+213 555 00 00 00", "city": "Algiers", "country": "Algeria",
          "linkedin": "https://www.linkedin.com/in/example", "skills": ["networking"], "education": [{"title": "Telecoms", "place": "Test School"}]}


class Sites(ThreadingHTTPServer):
    """Every job site there is, as far as the browser knows."""
    daemon_threads = True

    def __init__(self, folder):
        self.sent, self.seen, self.variants = [], [], {}
        super().__init__(("127.0.0.1", 0), Site)
        key, cert = str(folder / "key.pem"), str(folder / "cert.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2", "-subj", "/CN=sample.test"], check=True, capture_output=True)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.socket = context.wrap_socket(self.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        pass


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, code, body=b"", kind="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        form = FORMS.get(self.headers.get("Host", "").split(":")[0])
        if not form:
            return self.answer(404)
        self.server.seen.append(self.path)
        body = (ROOT / "tests" / "forms" / f"{form}.html").read_text(encoding="utf-8")
        variant = next((v for at, v in self.server.variants.items() if self.path.startswith(at)), "ok")
        self.answer(200, body.replace("<body>", f"<body><script>window.VARIANT = {json.dumps(variant)};</script>", 1).encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/submit-log":
            self.server.sent.append(json.loads(body))
        self.answer(200, b"ok")


# Set by tests/windows/installer.py, to test the installed copy with the Python that came with it.
PROGRAM = os.environ["DOSSIER_PROGRAM"].split("|") if os.environ.get("DOSSIER_PROGRAM") else [sys.executable, str(ROOT / "dossier.py")]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class OwnBrowser(unittest.TestCase):
    path = None

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="dossier-own-"))
        self.sites, self.port, self.count, self.process = Sites(self.temp), free_port(), 0, None
        self.log = open(self.temp / "log.txt", "w+", encoding="utf-8")
        self.run_app()
        settings = self.api("GET", "/api/settings")
        self.api("PUT", "/api/settings", {**settings, "auto": False})  # before the profile, so that no job site is searched
        self.api("PUT", "/api/profile", PERSON)
        self.api("PUT", "/api/apply/resume", {"name": "Amina-Test.pdf", "data": base64.b64encode(b"%PDF-1.4 sample\n%%EOF").decode()})

    def tearDown(self):
        self.stop_app()
        self.sites.shutdown()
        self.sites.server_close()
        self.log.seek(0)
        said = self.log.read()
        self.log.close()
        if "Traceback" in said:
            print(said)
        for _ in range(20):
            shutil.rmtree(self.temp, ignore_errors=True)
            if not self.temp.exists():
                break
            time.sleep(0.5)

    def run_app(self):
        flags = [f"--host-resolver-rules=MAP * 127.0.0.1:{self.sites.server_address[1]}, EXCLUDE 127.0.0.1", "--ignore-certificate-errors", "--no-proxy-server"]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            flags.append("--no-sandbox")
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "DOSSIER_BROWSER_ARGS": " ".join(f"'{f}'" for f in flags), **({"DOSSIER_BROWSER": self.path} if self.path else {})}
        self.process = subprocess.Popen([*PROGRAM, "--port", str(self.port), "--data", str(self.temp / "data"), "--no-browser"], cwd=ROOT, env=env, stdout=self.log, stderr=self.log)
        self.until(self.up, "Dossier to start", 30)

    def up(self):
        try:
            return self.api("GET", "/api/state")
        except OSError:
            return None

    def stop_app(self):
        if self.process and self.process.poll() is None:
            self.api("POST", "/api/quit", {})
            self.process.wait(40)

    def api(self, method, path, body=None):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=100)
        con.request(method, path, json.dumps(body or {}), {"X-Dossier": "1", "Content-Type": "application/json"})
        res = con.getresponse()
        got = json.loads(res.read())
        con.close()
        self.assertEqual(res.status, 200, f"{method} {path}: {got}")
        return got

    def until(self, check, what, limit=100):
        end = time.time() + limit
        while time.time() < end:
            got = check()
            if got:
                return got
            time.sleep(0.4)
        self.log.flush()
        self.fail(f"Timed out waiting for {what}. {(self.temp / 'log.txt').read_text(encoding='utf-8')[-2000:]} {self.api('GET', '/api/apply')['items']} {self.own()} The sites were asked for: {self.sites.seen}")

    def own(self):
        return self.api("GET", "/api/apply")["own"]

    def add(self, variant="ok", approve=True, site="greenhouse"):
        self.count += 1
        n, uuid = self.count, f"00000000-0000-4000-8000-{self.count:012d}"
        url = {"greenhouse": f"https://job-boards.greenhouse.io/sample-co/jobs/{n}", "lever": f"https://jobs.lever.co/sample-co/{uuid}", "careers": f"https://careers.sample.test/{variant}/{n}", "components": f"https://careers.components.test/{variant}/{n}"}[site]
        if site not in ("careers", "components"):
            self.sites.variants[url.split("/", 3)[3].join(("/", ""))] = variant
        job = self.api("POST", "/api/jobs", {"title": f"Network technician {n}", "company": f"Sample Co {n}", "url": url, "description": "Networking."})["id"]
        if approve:
            self.api("POST", f"/api/jobs/{job}/approve")
        return job

    def item(self, job):
        return next((i for i in self.api("GET", "/api/apply")["items"] if i["job_id"] == job), None)

    def settled(self, job, *states):
        return self.until(lambda: (lambda i: i and i["state"] in states and i)(self.item(job)), f"job {job} to be {states}")

    def through(self, job):
        """Answers what Dossier asks, until the application is out."""
        for _ in range(4):
            item = self.settled(job, "questions", "applied", "needs_you", "unsure")
            if item["state"] != "questions":
                return item
            answers = [{"question": q["question"], "answer": next(a for words, a in REPLIES if words in q["question"].lower())} for q in item["questions"]]
            self.api("POST", f"/api/apply/{job}/answers", {"answers": answers})
        self.fail("It keeps asking")

    # ----- the tests -----
    def test_applies_by_itself(self):
        """Nobody opens a window or installs anything: auto-apply is on, so the app starts its browser and sends."""
        job = self.add()
        self.assertFalse(self.own()["running"])
        self.api("PUT", "/api/apply/settings", {"on": True, "mode": "send"})
        item = self.through(job)
        self.assertEqual(item["state"], "applied", item)
        self.assertEqual(len(self.sites.sent), 1)
        self.assertEqual(self.sites.sent[0]["email"], PERSON["email"])
        self.assertTrue(self.own()["running"])
        self.api("POST", "/api/browser/open")
        # Started again: the browser of the last run is gone, and the next application goes out from a new one. The answers are known now.
        self.stop_app()
        self.run_app()
        second = self.add()
        self.assertEqual(self.through(second)["state"], "applied")
        self.assertEqual(len(self.sites.sent), 2)

    def test_past_jobs_on_a_form_made_of_components(self):
        self.api("PUT", "/api/profile", {**self.api("GET", "/api/profile"), "experience": [
            {"title": "Lab assistant", "place": "Sample Labs", "dates": "Sep 2025 to Present"}, {"title": "Technician", "place": "Example Telecom", "dates": "Jul 2024 to Sep 2024"}],
            "education": [{"title": "BSc in Computer Science", "place": "University of Example", "dates": "2021 to 2024"}]})
        job = self.add("ok", site="components")
        self.api("PUT", "/api/apply/settings", {"on": True, "mode": "send", "others": True})
        self.assertEqual(self.through(job)["state"], "applied", self.item(job))
        sent = self.sites.sent[0]
        self.assertEqual([sent.get(k) for k in ("company0", "company1", "to1m", "school", "degree", "team")],
                         ["Sample Labs", "Example Telecom", "September", "University of Example", "Bachelor's Degree", "Networks"])

    def test_the_person_submits(self):
        """Check mode, on a careers site of its own: filled in, never sent."""
        job = self.add("ok", site="careers")
        self.api("PUT", "/api/apply/settings", {"on": True, "mode": "check"})
        time.sleep(7)
        self.assertFalse(self.own()["running"], "in check mode it waits until the person starts")
        self.api("POST", "/api/browser/begin")
        item = self.settled(job, "needs_you", "questions", "unsure", "applied")
        self.assertEqual((item["state"], item["reason"]), ("needs_you", "check"), item)
        self.assertTrue(self.api("POST", "/api/browser/show", {"job_id": job})["ok"])
        self.assertEqual(self.sites.sent, [])

    def test_a_captcha_is_left_to_the_person(self):
        first = self.add()
        self.api("PUT", "/api/apply/settings", {"on": True, "mode": "send"})
        self.assertEqual(self.through(first)["state"], "applied")
        job = self.add("captchafirst")
        item = self.through(job)
        self.assertEqual((item["state"], item["reason"]), ("needs_you", "captcha"), item)
        self.assertTrue(self.api("POST", "/api/browser/show", {"job_id": job})["ok"], "its tab is still open")
        self.assertEqual(len(self.sites.sent), 1)

    def test_off_means_off(self):
        self.add()
        time.sleep(12)
        self.assertFalse(self.own()["running"])
        self.api("PUT", "/api/apply/settings", {"on": True, "mode": "send", "browser": "mine"})
        time.sleep(12)
        self.assertFalse(self.own()["running"])
        self.assertEqual(self.sites.seen, [])


if __name__ == "__main__":
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        OwnBrowser.path = sys.argv.pop(1)
    print("Browser:", OwnBrowser.path or browser.find())
    unittest.main(verbosity=2)
