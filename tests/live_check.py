"""Reads every job site once for real and prints what came back. Run by hand: python tests/live_check.py [name ...]"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import sources  # noqa: E402
from app.core import location_fit  # noqa: E402
from app.db import Store  # noqa: E402

WANT = {"searches": ["network engineer", "embedded", "technical support"], "job_types": ["Part-time"], "country": "Algeria",
        "regions": ["Africa", "North Africa", "MENA", "EMEA", "Middle East"], "boards": []}

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    WANT["store"] = Store(tempfile.mkdtemp(prefix="dossier-live-"))
    start, total, links = time.time(), 0, set()
    plan = [(name, lambda f=fetch: f(WANT)) for key, (name, fetch) in sources.FEEDS.items() if not sys.argv[1:] or key in sys.argv[1:]]
    print(f"{'source':32} jobs  open  unsure  closed  newest")
    for name, jobs, error in sources.read_all(plan):
        fits = [location_fit(j["location_full"], WANT, WANT["country"]) for j in jobs]
        bad = [j for j in jobs if not j["title"] or not j["url"].startswith("https://")]
        total += len(jobs)
        links |= {j["url"] for j in jobs}
        print(f"{name:32} {len(jobs):4}  {fits.count('open'):4}  {fits.count('unknown'):6}  {fits.count('closed'):6}  "
              f"{max([j['posted'] for j in jobs], default='')}  {error}{getattr(jobs, 'note', '')}{f' {len(bad)} without a title or link' if bad else ''}")
    print(f"{total} jobs, {len(links)} different links, {time.time() - start:.0f} seconds")
