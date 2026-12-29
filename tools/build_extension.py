"""Makes the full extension: Dossier in one install, with no program beside it.

python tools/build_extension.py            writes dist/dossier-extension/ and a ZIP of it
python tools/build_extension.py --check    also fails when the program reads a site the extension may not reach

It puts together what is in this repository (extension/, static/ and app/) with Pyodide, which is Python for the browser. That is downloaded
once, at one exact version whose checksum is written down here, and kept in dist/. Nothing is compiled or rewritten.
"""
import argparse
import base64
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "dist"
PYODIDE = "https://registry.npmjs.org/pyodide/-/pyodide-314.0.8.tgz"
CHECKSUM = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="  # sha512, as npm gives it
PARTS = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")
VERSION = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))["version"]

# Where jobs are read, then the two addresses of the list of companies (app/companies.py), and at the end where a person's own Cloudflare relay is. Anything else is asked for with the "Allow other sites" button.
SITES = """
himalayas.app weworkremotely.com remoteok.com remotive.com jobicy.com 4dayweek.io remotefirstjobs.com www.arbeitnow.com www.workingnomads.com
www.workwithindies.com www.realworkfromanywhere.com www.python.org www.jobs4dz.com www.golangprojects.com www.fossjobs.net remowork.life remoteyeah.com
jobs.wordpress.net cryptocurrencyjobs.co builtwithdjango.com hn.algolia.com news.ycombinator.com raw.githubusercontent.com api.github.com
boards-api.greenhouse.io api.lever.co api.eu.lever.co api.ashbyhq.com *.teamtailor.com *.jobs.personio.de *.jobs.personio.com *.bamboohr.com *.breezy.hr
*.pinpointhq.com *.rippling.com *.recruitee.com *.homerun.co
github.com release-assets.githubusercontent.com
*.workers.dev
""".split()
LEADS_TO = {"github.com": "release-assets.githubusercontent.com"}  # a file of a release is sent on, and the browser wants permission for both ends


def pyodide():
    kept = OUT / PYODIDE.rsplit("/", 1)[1]
    if not kept.exists():
        print("Downloading", PYODIDE)
        with urllib.request.urlopen(PYODIDE, timeout=120) as r:
            data = r.read()
        kept.write_bytes(data)
    data = kept.read_bytes()
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != CHECKSUM:
        kept.unlink()
        sys.exit("Pyodide isn't the file it should be, so it was thrown away")
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        return {name: tar.extractfile("package/" + name).read() for name in PARTS}


def manifest():
    m = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    m.update(name="Dossier", minimum_chrome_version="137", options_page="index.html",
             description="Finds jobs that match your profile, tailors your resume and fills in the application forms. Everything stays in your browser.")
    del m["content_scripts"]  # it only links the extension to the program
    m["host_permissions"] = [h for h in m["host_permissions"] if not h.startswith("http://")] + [f"https://{s}/*" for s in SITES]
    return m


def reachable(host):
    allowed = [re.match(r"https://([^/]+)/", h)[1] for h in manifest()["host_permissions"]]
    return any(host == a or (a.startswith("*.") and host.endswith(a[1:])) for a in allowed)


def hosts(code):
    """The sites named in a piece of the program, and where those send a reader on to."""
    found = {re.sub(r"^\{\w*\}", "x", h) for h in re.findall(r"https://((?:\{\w*\}\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+)", code)}
    return found | {LEADS_TO[h] for h in found & LEADS_TO.keys()}


def unreachable():
    """Addresses the job sources read that the extension has no permission for."""
    found = set().union(*(hosts((ROOT / "app" / f"{name}.py").read_text(encoding="utf-8")) for name in ("sources", "feeds", "boards", "finder", "companies")))
    return sorted(h for h in found if h != "teamtailor.com" and not reachable(h))  # that one only names an XML format


def build(out=OUT / "dossier-extension"):
    OUT.mkdir(exist_ok=True)
    shutil.rmtree(out, ignore_errors=True)
    skip = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(ROOT / "extension", out, ignore=skip)
    for f in (ROOT / "static").rglob("*"):
        to = out / f.relative_to(ROOT / "static")
        if f.is_file() and f.name not in ("dossier.ico", "app.webmanifest"):
            if to.exists():
                sys.exit(f"{to.relative_to(out)} is in static/ and in extension/")
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, to)
    page = (out / "index.html").read_text(encoding="utf-8").replace('<link rel="manifest" href="/app.webmanifest">\n', "")
    first, last = '<script src="/js/theme.js"></script>', "</body>"
    if first not in page or last not in page:
        sys.exit("static/index.html changed, so this script has to change too")
    page = page.replace(first, '<script src="/engine/page.js"></script>\n' + first).replace(last, '<script src="/pair.js"></script>\n' + last)
    (out / "index.html").write_text(page, encoding="utf-8", newline="\n")
    engine = out / "engine"
    shutil.copytree(ROOT / "app", engine / "program" / "app", ignore=skip)
    files = ["port.py", *(f.relative_to(engine / "program").as_posix() for f in sorted((engine / "program").rglob("*.py")))]
    (engine / "files.json").write_text(json.dumps(files), encoding="utf-8")
    (engine / "python").mkdir()
    for name, data in pyodide().items():
        (engine / "python" / name).write_bytes(data)
    (engine / "python" / "LICENSE.txt").write_text(
        "Pyodide, unchanged, from " + PYODIDE + "\nLicense: Mozilla Public License 2.0, https://www.mozilla.org/MPL/2.0/\nSource: https://github.com/pyodide/pyodide\n"
        "It contains CPython, under the Python Software Foundation License, https://docs.python.org/3/license.html\n", encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(manifest(), indent=2) + "\n", encoding="utf-8")
    shutil.copy(ROOT / "LICENSE", out / "LICENSE")
    shutil.copy(ROOT / "NOTICES.md", out / "NOTICES.md")
    return out


def pack(folder):
    target = folder.parent / f"dossier-extension-{VERSION}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                info = zipfile.ZipInfo(f.relative_to(folder).as_posix(), (2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, f.read_bytes())
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Makes the full Dossier extension")
    parser.add_argument("--check", action="store_true")
    if parser.parse_args().check and unreachable():
        sys.exit("Add these to SITES: " + ", ".join(unreachable()))
    made = build()
    print(made, pack(made), sep="\n")
