"""Makes the Windows installer, dist/Dossier-Setup.exe: Dossier with Python in it. Needs Windows and Inno Setup 6.

python tools/build_installer.py

Python is the official embeddable package from python.org, at one exact version whose checksum is written down here.
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist"
PYTHON = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
CHECKSUM = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"  # sha256, from python.org's page for this release
VERSION = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))


def python():
    kept = OUT / PYTHON.rsplit("/", 1)[1]
    if not kept.exists():
        print("Downloading", PYTHON, flush=True)
        with urllib.request.urlopen(PYTHON, timeout=120) as r:
            kept.write_bytes(r.read())
    data = kept.read_bytes()
    if hashlib.sha256(data).hexdigest() != CHECKSUM:
        kept.unlink()
        sys.exit("Python isn't the file it should be, so it was thrown away")
    return data


def folder():
    """The program folder, as it will be on the person's computer."""
    OUT.mkdir(exist_ok=True)
    out = OUT / "windows"
    shutil.rmtree(out, ignore_errors=True)
    for name in ("app", "static", "extension"):
        shutil.copytree(ROOT / name, out / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("dossier.py", "LICENSE", "NOTICES.md"):
        shutil.copy(ROOT / name, out / name)
    (out / "installed").write_text("Dossier was installed with Dossier-Setup.exe. Its data is in %LOCALAPPDATA%\\Dossier\n", encoding="utf-8")
    with zipfile.ZipFile(io.BytesIO(python())) as z:
        z.extractall(out / "python")
    paths = next((out / "python").glob("python*._pth"))  # this Python looks only where this file says
    paths.write_text(paths.read_text(encoding="utf-8").rstrip() + "\n..\n", encoding="utf-8")
    return out


def compiler():
    places = [Path(os.environ[v]) / "Inno Setup 6" / "ISCC.exe" for v in ("ProgramFiles(x86)", "ProgramFiles") if os.environ.get(v)]
    return shutil.which("ISCC") or next((str(p) for p in places if p.exists()), None) or sys.exit("Inno Setup 6 is needed: https://jrsoftware.org/isdl.php")


if __name__ == "__main__":
    tool = compiler()
    made = folder()
    subprocess.run([tool, "/Qp", f"/DFolder={made}", f"/DOut={OUT}", f"/DNumber={VERSION['version']}", f"/DVersion={VERSION['version_name']}",
                    str(ROOT / "installer" / "windows" / "dossier.iss")], check=True)
    print(OUT / "Dossier-Setup.exe")
