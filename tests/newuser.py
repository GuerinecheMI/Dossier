"""An empty Dossier for trying the first run without the internet: python tests/newuser.py <port> <folder that stands in for Downloads>"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import newcomer, sources  # noqa: E402
from app.reader import job  # noqa: E402

TITLES = ("Network Engineer", "Graphic Designer", "Accountant", "Software Engineer", "Customer Support", "Translator", "Data Analyst", "Technical Support", "Content Writer")
TEXT = "About the job\n\nYou work remotely with a small team. Skills that help: Python, Linux, VLAN, Figma, Photoshop, Excel, React, TypeScript, writing.\n\nWhat we offer\n\n- Paid leave\n- A yearly meeting"


def feed(name, n):
    def read(want):
        time.sleep(0.25 * (n + 1))
        return [job(name, t if i % 2 else f"Junior {t}", f"Example {name} {i}", f"https://job-boards.greenhouse.io/example-{n}{i}/jobs/{5000000 + 100 * n + i}", "Worldwide", "", "2026-12-20", TEXT) for i, t in enumerate(TITLES)]
    return name, read


if __name__ == "__main__":
    import tempfile
    from app import server
    from app.db import Store
    folder = Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    newcomer.downloads = lambda: folder
    sources.FEEDS = {f"f{n}": feed(name, n) for n, name in enumerate(("Example Jobs", "Sample Board", "Demo Work", "Remote Example"))}
    server.DEFAULT_SETTINGS["feeds"] = {k: True for k in sources.FEEDS}
    main = server.make_server(Store(tempfile.mkdtemp(prefix="dossier-newuser-")), int(sys.argv[1]))
    print(f"http://127.0.0.1:{main.server_address[1]}", flush=True)
    threading.Thread(target=main.serve_forever, daemon=True).start()
    while True:
        time.sleep(60)
