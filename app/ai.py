"""Who does the AI work, and the tasks on their way. The guidelines and the checks are in writer.py. The contract is docs/ai.md.

Every AI is optional. Two kinds of work. Small work (which detail a field asks for, which button opens the form) goes to the AI in the browser
when the person chose one: Chrome's own, or the model that the extension downloads. Writing goes to the AI the person chose, with their own key, with their own relay (relay/README.md), or else to the one in the browser.
Only what a company's AI writes with the person's key may go out unseen.

A task that the browser runs is handed out with its prompt, and the reply comes back through /text. A task for a key or for
Ollama runs here in a thread, because a browser extension is stopped when one request takes over 30 seconds.
"""
import importlib
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from . import core, resume, writer
from .core import Refused

WRITERS = ("openai", "anthropic", "relay", "ollama")
BROWSER = ("chrome", "model")  # the AIs a browser can have, see extension/ai/engine.js
CLOUD = {"openai": "OpenAI", "anthropic": "Anthropic"}
NAMES = {**CLOUD, "relay": "Your relay"}  # those that need a key or a code
DEFAULTS = {"builtin": "", "writer": "", "relay": "", "url": "http://127.0.0.1:11434", "model": "",
            "models": {"openai": "gpt-6.2-sol", "anthropic": "claude-sonnet-5-6"}, "style": "", "review": False}
KEYS = "ai_keys"  # in the store, never in a backup, a reply or a log
SMALL = ("fields", "button")
KEEP, WAIT, TIMEOUT = 100, 15, 180


# ---------- settings ----------

def clean(raw):
    raw = raw if isinstance(raw, dict) else {}
    models = raw.get("models") if isinstance(raw.get("models"), dict) else {}

    def text(value, limit):
        return str(value if value is not None else "").strip()[:limit]
    chosen = raw.get("writer")
    if chosen is None and raw.get("on") and raw.get("model"):  # saved before there was a choice
        chosen = "ollama"
    small = "chrome" if raw.get("builtin") is True else raw.get("builtin")  # it was a switch before there was a choice
    return {"builtin": small if small in BROWSER else "", "relay": relay_address(raw.get("relay")), "writer": chosen if chosen in WRITERS else "",
            "url": text(raw.get("url"), 200).rstrip("/") or DEFAULTS["url"], "model": text(raw.get("model"), 100),
            "models": {k: re.sub(r"[^\w.:/-]", "", text(models.get(k), 100)) or v for k, v in DEFAULTS["models"].items()},
            "style": text(raw.get("style"), 1000), "review": raw.get("review") is True}


def relay_address(value):
    """The relay's address without a path, or "" when it isn't one. https only, except on this computer."""
    text = str(value or "").strip()[:200]
    try:
        u = urlsplit(text if "://" in text else "https://" + text)
        if u.hostname and not u.username and (u.scheme == "https" or u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")):
            return f"{u.scheme}://{u.hostname}" + (f":{u.port}" if u.port else "") if text else ""
    except ValueError:
        pass
    return ""


def _keys(store):
    found = store.get(KEYS)
    return found if isinstance(found, dict) else {}


def view(app):
    """What the interface may know: whether there is a key, never the key."""
    return {"keys": {k: bool(_keys(app.store).get(k)) for k in NAMES}, "ready": bool(chosen(app))}


def save_key(app, body):
    who, key = body.get("who"), str(body.get("key") or "").strip()
    if who not in NAMES:
        raise Refused("Choose OpenAI, Anthropic or your relay", 400)
    if key and not re.fullmatch(r"[\x21-\x7e]{16,400}" if who == "relay" else r"[\x21-\x7e]{20,400}", key):
        raise Refused("The access code has 16 characters or more, without spaces" if who == "relay" else "That doesn't look like an API key. Copy it again, without spaces", 400)
    with app.store.lock:
        keys = {k: v for k, v in _keys(app.store).items() if k != who}
        app.store.put(KEYS, {**keys, **({who: key} if key else {})})
    return view(app)


def chosen(app):
    """The AI that writes, if it is set up."""
    ai = app.settings["ai"]
    who = ai["writer"]
    if who == "ollama":
        return who if ai["model"] else ""
    return who if _keys(app.store).get(who) and (who != "relay" or ai["relay"]) else ""


def engine(app, kind, builtin, unread=False):
    """Who does this kind of work: "builtin", one of WRITERS, or "" for nobody. builtin lists the AIs that the browser asking has ready.

    unread: nobody looks at the form before it's sent. Then the downloaded model may not say what a field asks for, because it gets some wrong (docs/ai.md)."""
    small = app.settings["ai"]["builtin"]
    local = "builtin" if small in (builtin if isinstance(builtin, list) else []) and not (unread and kind == "fields" and small == "model") else ""
    return local or chosen(app) if kind in SMALL else chosen(app) or local


def unseen(app, by):
    """Whether what this AI writes may be sent without the person reading it first."""
    return by in CLOUD and not app.settings["ai"]["review"]


# ---------- asking ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # a key must never follow a redirect to somewhere else
        return None


def _post(url, headers, body, local=False):
    handlers = [_NoRedirect()] + ([urllib.request.ProxyHandler({})] if local else [])
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers})
    with urllib.request.build_opener(*handlers).open(req, timeout=TIMEOUT) as r:
        return json.loads(r.read(5_000_000))


def _openai(key, model, task):
    data = _post("https://api.openai.com/v1/responses", {"Authorization": "Bearer " + key}, {
        "model": model, "store": False, "reasoning": {"effort": "low"}, "max_output_tokens": 16000,
        "input": [{"role": "system", "content": task["system"]}, {"role": "user", "content": task["prompt"]}],
        "text": {"format": {"type": "json_schema", "name": "reply", "strict": True, "schema": task["schema"]}}})
    parts = [c for item in data.get("output", []) if item.get("type") == "message" for c in item.get("content", [])]
    if any(c.get("type") == "refusal" for c in parts):
        raise Refused("OpenAI declined to write this", 502)
    if data.get("status") == "incomplete":
        raise Refused("OpenAI stopped halfway. Try again", 502)
    return "".join(c.get("text", "") for c in parts if c.get("type") == "output_text")


def _anthropic(key, model, task):
    data = _post("https://api.anthropic.com/v1/messages", {"x-api-key": key, "anthropic-version": "2026-10-21"}, {
        "model": model, "max_tokens": 16000, "system": task["system"], "messages": [{"role": "user", "content": task["prompt"]}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": task["schema"]}}})
    if data.get("stop_reason") == "refusal":
        raise Refused("Anthropic declined to write this", 502)
    if data.get("stop_reason") == "max_tokens":
        raise Refused("Anthropic stopped halfway. Try again", 502)
    return "".join(c.get("text", "") for c in data.get("content", []) if c.get("type") == "text")


def _relay(key, address, task):
    return str(_post(address + "/write", {"Authorization": "Bearer " + key, "User-Agent": "Dossier"}, task, address.startswith("http:")).get("reply") or "")


def _why(who, e):
    """A plain reason. The company's own words can be long, so only the short message is kept."""
    name = NAMES[who]
    said = ""
    try:
        said = str(_message(json.loads(e.read(20000)).get("error")))[:200]
    except (ValueError, OSError, AttributeError):
        pass
    said = re.sub(r"\b(sk|key)-[\w*-]+", "(key)", said)
    if who == "relay":
        return {401: "Your relay didn't accept the access code. Check it in Settings", 404: "There is no Dossier relay at that address. Check it in Settings"
                }.get(e.code) or f"Your relay couldn't do it ({e.code}). {said}".strip()
    return {401: f"{name} didn't accept the key. Check it in Settings", 403: f"{name} doesn't allow this key to use that model",
            404: f"{name} doesn't know that model. Check its name in Settings", 429: f"{name} says the limit or the credit of this key is used up"
            }.get(e.code) or f"{name} couldn't do it ({e.code}). {said}".strip()


def _message(error):
    return error if isinstance(error, str) else (error or {}).get("message") or ""


def complete(app, who, task):
    """The reply of one AI, as text. Slow, so never called with the store locked."""
    ai = app.settings["ai"]
    try:
        if who == "ollama":
            reply = app.ollama("/api/chat", {"model": ai["model"], "stream": False, "format": task["schema"], "messages": [
                {"role": "system", "content": task["system"]}, {"role": "user", "content": task["prompt"]}]}, TIMEOUT)
            return str((reply.get("message") or {}).get("content") or "")
        if who == "relay":
            return _relay(_keys(app.store).get(who, ""), ai["relay"], {k: task[k] for k in ("system", "prompt", "schema")})
        return {"openai": _openai, "anthropic": _anthropic}[who](_keys(app.store).get(who, ""), task.get("model") or ai["models"][who], task)
    except urllib.error.HTTPError as e:
        raise Refused(_why(who, e) if who in NAMES else f"Ollama couldn't do it ({e.code}). Check the model's name in Settings", 502)
    except (OSError, ValueError) as e:
        raise Refused(f"No answer from {NAMES.get(who, 'Ollama').lower() if who == 'relay' else NAMES.get(who, 'Ollama')}. Check the connection ({type(e).__name__})", 502)


# ---------- tasks ----------

def add(app, kind, by, ask, **more):
    """Remembers a task and returns what the browser needs to carry it out."""
    task = {"id": secrets.token_urlsafe(12), "kind": kind, "by": by, "ask": ask, "tries": 0, "reply": None, "running": False,
            "with": app.settings["ai"]["builtin"], **more}
    app.ai_tasks[task["id"]] = task
    while len(app.ai_tasks) > KEEP:
        del app.ai_tasks[next(iter(app.ai_tasks))]
    return public(task)


def public(task):
    out = {"id": task["id"], "kind": task["kind"], "by": task["by"]}
    return {**out, "with": task["with"], **task["ask"]} if task["by"] == "builtin" else out


def start(app, body):
    """A letter, a CV, the descriptions in the profile or a test that the person asked for."""
    kind = body.get("kind")
    by = engine(app, kind, body.get("builtin"))
    if not by:
        raise Refused("There is no AI to do this yet. Set one up in Settings", 400)
    if kind == "test":
        return add(app, kind, by, {"system": "Reply with the word asked for.", "prompt": "The word is: ready", "schema": writer._object(word=writer.TEXT)})
    if kind == "about":
        return add(app, kind, by, writer.about_task(app.profile, app.settings["ai"]["style"]))
    try:
        job = app.need(body.get("job_id"))
    except (TypeError, ValueError):
        raise Refused("Which job?", 400)
    if kind == "prep":
        return _part("prep").task(app, job, by)
    return prepare(app, kind, job, by, ask_first=True)


def _part(name):
    """polish.py and prep.py use this file, so they are only fetched when they are needed."""
    return importlib.import_module("." + name, __package__)


def prepare(app, kind, job, by, ask_first=False):
    """ask_first: a new resume waits as suggestions. Without it, for auto-apply with the person's own AI, what passed the checks is used."""
    profile, style = app.profile, app.settings["ai"]["style"]
    if not profile["full_name"]:
        raise Refused("Fill in your profile first. Everything is written from it", 400)
    if kind == "letter":
        draft = core.write_letter(job, profile)
        return add(app, kind, by, writer.letter_task(job, profile, draft, style), job_id=job["id"], draft=draft)
    if kind == "cv":
        with app.store.lock:
            saved = app.resume(job["id"])
            made = resume.build(job, profile, {**saved["choices"], "rewrite": {}})  # from the person's own words, not from an earlier rewrite
        lines = writer.cv_lines(made, profile)
        return add(app, kind, by, writer.cv_task(job, profile, made, lines, style), job_id=job["id"], lines=lines, ask_first=ask_first)
    raise Refused("Not something the AI does", 400)


def _task(app, body):
    task = app.ai_tasks.get(body.get("id")) if isinstance(body.get("id"), str) else None
    if not task:
        raise Refused("That took too long, or Dossier was restarted. Try again", 410)
    return task


def run(app, body):
    """Runs a task here. Answers {"pending": true} when it isn't ready yet, and then the browser asks again."""
    task = _task(app, body)
    if task["by"] == "builtin":
        raise Refused("The browser does this one", 400)

    def work():
        try:
            task["reply"] = complete(app, task["by"], task["ask"])
        except Refused as e:
            task["reply"] = e
        except Exception as e:  # a reply of an unknown shape
            task["reply"] = Refused(f"The AI's reply couldn't be read ({type(e).__name__})", 502)
        finally:
            task["running"] = False
    with app.store.lock:
        if task["reply"] is None and not task["running"]:
            task["running"] = True
            threading.Thread(target=work, daemon=True).start()
    end = time.time() + WAIT
    while task["reply"] is None and time.time() < end:
        time.sleep(0.05)
    reply, task["reply"] = task["reply"], None
    if reply is None:
        return {"pending": True}
    if isinstance(reply, Refused):
        app.ai_tasks.pop(task["id"], None)
        raise reply
    return finish(app, task, reply)


def text(app, body):
    """The reply of the browser's own AI."""
    task = _task(app, body)
    if task["by"] != "builtin":
        raise Refused("This one isn't for the browser", 400)
    return finish(app, task, str(body.get("text") or "")[:60000])


def finish(app, task, reply):
    """Checks a reply. One that fails gets a second try, told what was wrong."""
    result, wrong = READ[task["kind"]](app, task, reply)
    if wrong and not task["tries"]:
        task.update(tries=1, first=result, ask=writer.again(task["ask"], wrong))
        return {"task": public(task)}
    app.ai_tasks.pop(task["id"], None)
    return {"result": KEEP_IT[task["kind"]](app, task, result, wrong)}


def _job(app, task):
    return app.need(task["job_id"])


def _companion():
    from . import companion  # it uses this file, so it is only fetched when needed
    return companion


def _keep_letter(app, task, letter, wrong):
    if wrong:
        raise Refused("The AI kept adding things your profile doesn't say, so your letter is unchanged: " + ", ".join(wrong[:5]), 422)
    app.save_letter(_job(app, task), letter, "Letter written with AI")
    return {}


def _keep_cv(app, task, made, wrong):
    first = task.get("first") or {}
    if made is None:
        made = first
    if not made:
        raise Refused("The AI's reply couldn't be read, so your resume is unchanged. Try again", 422)
    # What passed in either try is used. The rest stays in the person's own words.
    made = {**first, **made, "rewrite": {**first.get("rewrite", {}), **made["rewrite"]}}
    if task["ask_first"]:
        _part("polish").put(app, task["job_id"], made)
        return {"changed": len(made["rewrite"]) + ("summary" in made) + ("headline" in made), "kept": len(wrong)}
    with app.store.lock:
        now = app.resume(task["job_id"])["choices"]
        app.save_choices(task["job_id"], {**now, **made}, "Resume tailored with AI")
    return {"changed": len(made["rewrite"]) + ("summary" in made) + ("headline" in made), "kept": len(wrong)}


def _keep_about(app, task, made, wrong):
    """Goes back to the page, where the person reads and saves it. What failed twice is left out."""
    return {"about": {**(task.get("first") or {}), **made}, "kept": len(wrong)}


def _keep_answer(app, task, answer, wrong):
    """An answer to a question on a form. With problems it is still a start for the person, and marked as such."""
    q = task["q"]
    if answer:
        ready = not wrong and unseen(app, task["by"]) and writer.sure(q, answer, app.profile)
        task["run"]["drafts"][q["question"]] = {"text": answer, "wrong": wrong, "send": ready}
    return {}


def _keep_fields(app, task, found, wrong):
    task["run"]["aliases"].update(found)
    return {}


READ = {
    "test": lambda app, task, r: (r, [] if "ready" in r.lower() else ["the word"]),
    "letter": lambda app, task, r: writer.read_letter(r, _job(app, task), app.profile, task["draft"]),
    "cv": lambda app, task, r: writer.read_cv(r, _job(app, task), app.profile, task["lines"]),
    "about": lambda app, task, r: writer.read_about(r, app.profile),
    "answer": lambda app, task, r: writer.read_answer(r, task["q"], _job(app, task), app.profile),
    "fields": lambda app, task, r: (writer.read_fields(r, task["labels"]), []),
    "fit": lambda app, task, r: (_companion().read_fit(r), [] if _companion().read_fit(r) else ["the reply couldn't be read"]),
    "reach": lambda app, task, r: _companion().read_reach(app, task, r),
    "prep": lambda app, task, r: _part("prep").read(app, task, r),
    "button": lambda app, task, r: (writer.read_button(r, task["texts"]), []),
}
KEEP_IT = {"test": lambda app, task, r, wrong: {"ok": not wrong}, "letter": _keep_letter, "cv": _keep_cv, "about": _keep_about, "answer": _keep_answer,
           "fields": _keep_fields, "button": lambda app, task, r, wrong: {"text": r},
           "fit": lambda app, task, r, wrong: r or {}, "reach": lambda app, task, r, wrong: _companion().keep_reach(app, task, r, wrong),
           "prep": lambda app, task, r, wrong: _part("prep").keep(app, task, r, wrong)}


def api(app, method, path, body):
    """Routes under /api/ai/ and /api/ext/ai/. Never called with the store locked."""
    if method != "POST" or path not in ("start", "run", "text"):
        raise Refused("Not found", 404)
    return {"start": start, "run": run, "text": text}[path](app, body)
