# The AI

Dossier works without any AI, and none is on until the person picks one in Settings. With one, open questions get a draft, letters and resumes can be written for one job,
and unusual form fields and buttons are recognised.

## The choices

There are two settings, because there are two places an AI can run. Both start at none.

| Setting | Value | What it is |
|---|---|---|
| `ai.builtin`: the AI in this browser | `""` | None |
| | `"chrome"` | The one built into Chrome |
| | `"model"` | Qwen3.5 2B (1.28 GB), downloaded by the extension |
| `ai.writer`: who writes | `""` | The AI in the browser, if there is one |
| | `"openai"`, `"anthropic"` | The company, with the person's own key |
| | `"relay"` | The person's own Cloudflare Worker, see [relay/README.md](../relay/README.md) |
| | `"ollama"` | Ollama on this computer |

An AI that happens to be available is never used unless it was picked.

## Who does what

| Work | Goes to |
|---|---|
| Small: which detail a field asks for, which button opens the form or its next step | The AI in the browser when it's ready, or else the writer |
| Writing: answers, letters, resumes | The writer, or else the AI in the browser |

- Finding fields and buttons is done by plain rules first (`form.js`, `apply.py`). The AI only sees what the rules don't know.
- Only what OpenAI or Anthropic writes may go out with auto-apply unread, when it passes the checks and “Show me every answer before it's sent” is off (`ai.review`).
  What a browser AI, the relay or Ollama writes is always shown to the person first.
- With “Choose jobs by itself” on and a key set, each chosen job first gets a letter and a resume from that AI, unless the person
  already wrote or changed them, or `ai.review` is on.

## The guidelines and the checks: `app/writer.py`

- `ANSWER`, `LETTER`, `CV`, `FIELDS` and `BUTTONS` are the whole brief. Change the writing there. The person's own wishes
  (`ai.style`) are added at the end and can't overrule the rules about truth.
- An AI never gets the person's name, email, phone or links.
- `WORDING` tells the AI to use the job post's own words for what the person has really done, and to answer as many of its points as the facts can.
- `problems(text, source, job, profile)` lists what the source doesn't back up: tools, numbers, names, ranks and results, links, placeholders,
  clichés. A reply with problems gets one more try. After that a letter is not saved, a resume line stays in the person's own words,
  and an answer goes to the person with the doubt written next to it.
- `core.review` does the part of the check that plain letters go through too (`core.unsupported_claims`), before anything is sent by itself:
  - Another name for the same thing is backed: JavaScript for JS, Kubernetes for k8s, customer support for customer service, network troubleshooting for “fixed routers”.
  - A related tool isn't: Angular for React, Docker for Kubernetes, Nagios for Zabbix (`OWN_THING` lists tools that `skills.py` files under one name).
  - Years count when the profile says them, or when the dates of the very work they are about add up to them. Three years as a waiter aren't three years of Python.
  - “I haven't used Angular yet” is no claim. “You need Angular” still counts as one, because the next words are often “and I know it”.
  - Employers and products that only the post names can't be claimed: “I worked at”, “I use”.
- A resume line may only use what its own entry says, and may not lose a number.
- When the person asks for a resume (`cv`), what comes back waits as suggestions (`polish.put`), and nothing changes until they accept it. Before auto-apply sends
  a job it chose by itself, the lines are used directly, because nobody is there to ask.
- Interview questions (`prep`, in `app/prep.py`) go through the same check: a note that claims something the profile doesn't show is dropped.
- Never drafted: salary, permits and visas, dates, consent, demographic and private questions (`may_draft`).
- An answer to a list of choices is only ever a suggestion.
- The AI's word is never enough to press a button that sends, signs in, pays or agrees (`HANDS_OFF`).
- The checks compare words. They can't notice every exaggeration, so the first texts of a new model deserve a read.

## Tasks: `app/ai.py`

A task is `{id, kind, by}`, and with `by: "builtin"` also `{with, system, prompt, schema}`, where `with` is `"chrome"` or `"model"`. `DossierAI.run(task, post)` in
`extension/ai/engine.js` does one to the end, both in the extension and in the app's page.

- `POST /api/ai/start` `{kind: "letter" | "cv" | "about" | "prep" | "test", job_id, builtin}` -> task. `about` writes the profile's headline, summary and introduction, and needs no job. `builtin` lists the AIs this browser has ready, such as `["model"]`.
- `POST /api/ai/run` `{id}`: Dossier asks the company, the relay or Ollama. `{"pending": true}` means ask again.
- `POST /api/ai/text` `{id, text}`: the reply of the AI in the browser.
- Both answer `{"result"}`, or `{"task"}` for the second try. The extension uses the same three under `/api/ext/ai/`.
- `PUT /api/ai/key` `{who, key}`. For `who: "relay"` the key is the access code. An empty key removes it. Keys are never returned, logged or put in a backup, and a restore keeps them.
- `GET /api/state` has `ai` (one was picked for the browser, or a writer is set up) and `writes` (`openai`, `anthropic`, `relay`, `ollama` or `""`).
- Settings: `ai: {builtin, writer, relay, url, model, models: {openai, anthropic}, style, review}`.

## The downloaded model

- `extension/ai/models.js` names the files, each at one exact version, and `fetch.js` downloads one to the extension's private storage. A download can be paused and carried on.
- `local.js` runs it in a page nobody sees (`chrome.offscreen`), with [wllama](https://github.com/ngxson/wllama): llama.cpp for the browser. It uses the graphics card when there is one.
  The page closes after three minutes without work, which frees the memory.
- An extension may not run code from outside its own files, so `tools/vendor_llama.mjs` writes wllama's workers to files. Run it again to update wllama.
- Dossier's page reaches the model through `pair.js`: `postMessage({dossier: "model", id, do, which, task})`, answered with `{dossier: "modeled", id, value or error}`.
- Even the 2B model names some fields wrongly. So it sorts fields only on forms that the person checks, where the result is marked as a guess, and never when Dossier sends by itself.
- `tests/models/tiny.gguf`, made by `tools/tiny_model.py`, has random weights. It writes nonsense, but it goes through all of the above in the browser test.

## Chrome's built-in AI, checked on 28 December 2026

- The Prompt API (`LanguageModel`) works in extensions from Chrome 138 and on pages from Chrome 148. It answers in English, Spanish, Japanese, German and French.
- It needs Windows 10 or 11, macOS 13, Linux or a Chromebook Plus, 22 GB free on the drive with the Chrome profile, and more than
  4 GB of graphics memory, or 16 GB of RAM with 4 cores. The download has to be started by a click.
  https://developer.chrome.com/docs/ai/get-started
- It is there in an extension's service worker (tried in Chromium 160). In Edge 159 it isn't there without a setting or a trial.

## Tested, and not tested

`tests/test_ai.py` and `tests/browser/test_real_server.js` use replies made up for the test. `tests/browser/test_ai_settings.js` downloads and runs the tiny model
in a real browser, and talks to the relay with a stand-in for Cloudflare's AI.

The downloaded model was tried on 28 December 2026: two invented people, two letters, four answers and two resumes, compared with the same eight texts written by
Claude Opus 5.6. Claude also did the scoring, out of 10 per text, and knew which was which, so take the numbers as rough.

- After Dossier's checks, Qwen3.5 2B reached about 27% of the points Claude's texts got, and the 0.8B version about 21%. It left three of the four answers empty, one letter was refused for claiming too much, and one resume line was swapped for a wrong one.
- Of 24 unusual field labels in several languages it named 17 correctly.
- The 0.8B version named 6 of 24 and left all four answers empty, so Dossier doesn't use it.
- Asking for the answer before `known` makes the 2B model answer more often, but it then said it had used a program that wasn't in the profile. That's why `known` comes first.
- On four processor cores without a graphics card, a text took 20 to 70 seconds.

So the downloaded model is a private, free helper for simple drafts, not a replacement for a large one.

Not tested yet: the writing of Chrome's built-in AI, Ollama, OpenAI, Anthropic or Cloudflare's model, and a relay that is really deployed. If you try one, please say in an issue how it went.
