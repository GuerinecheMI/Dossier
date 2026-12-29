"""Installs, starts, updates and removes Dossier for real on Windows: python tests/windows/installer.py dist/Dossier-Setup.exe

It uses the real program folder, the real data folder and port 8765, so it refuses to run on a computer that people use.
"""
import http.client
import json
import os
import subprocess
import sys
import time
from pathlib import Path

if os.name != "nt" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("DOSSIER_SPARE_PC")):
    sys.exit("This replaces the Dossier on this computer, so it only runs on a spare Windows PC. See docs/installer.md")

ROOT = Path(__file__).resolve().parent.parent.parent
SETUP = Path(sys.argv[1]).resolve()
LOCAL = Path(os.environ["LOCALAPPDATA"])
APP, DATA = LOCAL / "Programs" / "Dossier", LOCAL / "Dossier"
PYTHON, WINDOWLESS = APP / "python" / "python.exe", APP / "python" / "pythonw.exe"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def powershell(command):
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}  # a newer PowerShell above this one sets it to modules this one can't load
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], check=True, capture_output=True, text=True, env=env).stdout.strip()


def ask(method, path, body=None):
    con = http.client.HTTPConnection("127.0.0.1", 8765, timeout=60)
    try:
        con.request(method, path, json.dumps(body or {}), {"X-Dossier": "1", "Content-Type": "application/json"})
        res = con.getresponse()
        got = json.loads(res.read())
        assert res.status == 200, (method, path, got)
        return got
    finally:
        con.close()


def answers():
    try:
        return bool(ask("GET", "/api/settings"))
    except OSError:
        return False


def until(check, what, limit=60):
    end = time.time() + limit
    while time.time() < end:
        if check():
            return print("ok:", what, flush=True)
        time.sleep(0.5)
    sys.exit(f"Never happened: {what}. {state()}")


def state():
    """What the log says, and which programs there are."""
    log = DATA / "dossier.log"
    return "\n".join(("The log:", log.read_text(encoding="utf-8", errors="replace")[-6000:] if log.exists() else "There is none",
                      "On the port:", powershell("Get-NetTCPConnection -LocalPort 8765 | Format-Table State, LocalAddress, OwningProcess | Out-String"),
                      "Running:", powershell("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Format-List ProcessId, ParentProcessId, CreationDate, CommandLine | Out-String")))


def check(true, what):
    if not true:
        sys.exit(f"Wrong: {what}. {state()}")
    print("ok:", what, flush=True)


def owner():
    """The process that answers on Dossier's port, and its program."""
    lines = subprocess.run(["netstat", "-ano", "-p", "TCP"], check=True, capture_output=True, text=True).stdout.splitlines()  # PowerShell shows only one when there are two
    pids = [line.split()[-1] for line in lines if "127.0.0.1:8765 " in line and "LISTENING" in line]
    print("   on the port:", pids, flush=True)
    if len(pids) > 1:
        sys.exit(f"Wrong: two are running at once. {state()}")
    return (pids[0], powershell(f"(Get-Process -Id {pids[0]}).Path")) if pids else ("", "")  # none, for a moment, while one replaces another


def setup(*options):
    subprocess.run([str(SETUP), *SILENT, *options], check=True, timeout=300)


desktop, startup, menu = (Path(powershell(f"[Environment]::GetFolderPath('{p}')")) / "Dossier.lnk" for p in ("Desktop", "Startup", "Programs"))

print("\n== Install", flush=True)
setup()
check(all(p.exists() for p in (desktop, startup, menu)), "icons on the desktop, in the Start menu and in automatic start")
signature = powershell(f"$s = Get-AuthenticodeSignature '{PYTHON}'; \"$($s.Status) $($s.SignerCertificate.Subject)\"")
check(signature.startswith("Valid") and "Python Software Foundation" in signature, f"its Python is signed by its makers: {signature}")

print("\n== Start, the way Windows does at sign-in", flush=True)
os.startfile(startup)
until(answers, "it answers")
first, program = owner()
check(Path(program) == WINDOWLESS, f"it runs on its own Python: {program}")
check((DATA / "dossier.db").exists() and not (APP / "data").exists(), "the data is apart from the program")
ask("PUT", "/api/settings", {**ask("GET", "/api/settings"), "auto": False})  # so that no job site is searched
job = ask("POST", "/api/jobs", {"title": "Network technician", "company": "Sample Co", "url": "https://careers.sample.test/1", "description": "Networking."})["id"]

print("\n== Send a sample application with the installed copy", flush=True)
subprocess.run([sys.executable, str(ROOT / "tests" / "browser" / "own_browser.py"), "OwnBrowser.test_applies_by_itself"], check=True, timeout=600,
               env={**os.environ, "DOSSIER_PROGRAM": f"{PYTHON}|{APP / 'dossier.py'}"})

print("\n== Open it from the desktop while it runs", flush=True)
os.startfile(desktop)
until(lambda: ask("GET", "/api/apply")["own"]["running"], "its own window opens", 100)
check(owner()[0] == first, "it is still the same one")
until(lambda: len(powershell("(Get-Process pythonw).Id").split()) == 1, "the second one has ended")  # its files can't be replaced before that

print("\n== Update, while it runs with its window open", flush=True)
(APP / "app" / "left_over.py").write_text("")
setup("/TASKS=startup")
check(not answers(), "the installer stopped the old one")
check(not (APP / "app" / "left_over.py").exists(), "files of the old version are gone")
check(startup.exists() and not desktop.exists(), "the icons follow the choices")
subprocess.Popen([str(WINDOWLESS), str(APP / "dossier.py"), "--replace"], cwd=APP)  # what "Open Dossier" at the end does
until(answers, "the new one answers")
second = owner()[0]
check(second != first and ask("GET", f"/api/jobs/{job}")["company"] == "Sample Co", "it kept the data")

print("\n== Replace one that is running", flush=True)
subprocess.Popen([str(WINDOWLESS), str(APP / "dossier.py"), "--replace"], cwd=APP)
until(lambda: answers() and owner()[0] not in ("", second), "another one took over")

print("\n== Remove", flush=True)
subprocess.run([str(APP / "unins000.exe"), *SILENT], check=True, timeout=300)
until(lambda: not APP.exists(), "the program folder is gone")
check(not answers(), "it is stopped")
check(not any(p.exists() for p in (desktop, startup, menu)), "the icons are gone")
check((DATA / "dossier.db").exists(), "the data is kept")
print("\nThe installer works.")
