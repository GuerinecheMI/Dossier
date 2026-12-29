"""Starting, replacing and stopping the program from the command line."""
import http.client
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import dossier  # noqa: E402


class Start(unittest.TestCase):
    def setUp(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.temp = tempfile.TemporaryDirectory()
        from app.db import Store
        store = Store(self.temp.name)
        store.put("settings", {**(store.get("settings") or {}), "auto": False})  # no job site is searched
        store.con.close()  # Windows can't delete an open file

    def tearDown(self):
        dossier.stop(self.port)
        self.temp.cleanup()

    def run_it(self, *options):
        return subprocess.Popen([sys.executable, str(ROOT / "dossier.py"), "--port", str(self.port), "--data", self.temp.name, "--no-browser", *options],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def wait_for(self):
        for _ in range(120):
            if dossier.running(self.port):
                return
            time.sleep(0.25)
        self.fail("It didn't start")

    def test_replace_and_stop(self):
        first = self.run_it()
        self.wait_for()
        second = self.run_it("--replace")
        self.assertEqual(first.wait(40), 0)
        self.wait_for()
        self.assertIsNone(second.poll())
        stopping = self.run_it("--stop")
        self.assertEqual(second.wait(40), 0)  # first, because on Linux an ended child counts as running until its parent has asked
        self.assertEqual(stopping.wait(10), 0)
        self.assertFalse(dossier.running(self.port))

    def test_it_says_which_process_to_wait_for(self):
        process = self.run_it()
        self.wait_for()
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        con.request("POST", "/api/quit", headers={"X-Dossier": "1"})
        self.assertEqual(json.loads(con.getresponse().read()), {"pid": process.pid})
        con.close()
        self.assertEqual(process.wait(40), 0)

    def test_stop_when_none_runs(self):
        self.assertTrue(dossier.stop(self.port))

    def test_the_port_of_another_program(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", self.port))
            other.listen()
            self.assertEqual(self.run_it("--stop").wait(40), 0)


if __name__ == "__main__":
    unittest.main()
