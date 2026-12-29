import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_extension  # noqa: E402


class FullExtension(unittest.TestCase):
    def test_may_read_every_job_source(self):
        self.assertEqual(build_extension.unreachable(), [])

    def test_asks_for_no_more_than_it_needs(self):
        m = build_extension.manifest()
        self.assertNotIn("https://*/*", m["host_permissions"])
        self.assertFalse([h for h in m["host_permissions"] if h.startswith("http://")])
        self.assertNotIn("content_scripts", m)
        self.assertEqual(m["options_page"], "index.html")  # link.js looks at this

    def test_the_extension_folder_stays_the_one_for_the_program(self):
        m = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("options_page", m)
        self.assertIn("http://127.0.0.1:8765/*", m["host_permissions"])

    def test_no_file_is_in_both_folders(self):
        names = [{f.relative_to(ROOT / d).as_posix() for f in (ROOT / d).rglob("*") if f.is_file()} for d in ("static", "extension")]
        self.assertEqual(names[0] & names[1], set())

    def test_the_program_can_live_without_threads(self):
        """port.py replaces these names, so the program may not take them out of their modules."""
        for f in (ROOT / "app").glob("*.py"):
            self.assertIsNone(re.search(r"^\s*from (threading|time|socket|urllib\.request) import", f.read_text(encoding="utf-8"), re.M), f.name)


if __name__ == "__main__":
    unittest.main()
