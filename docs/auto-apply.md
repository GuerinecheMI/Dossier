# Auto-apply: how the parts talk to each other

Dossier (Python) decides what to send and with which answers. The browser extension opens the form, fills it, presses
submit and reports what happened. Facts are never guessed: a required question with no known answer stops that application and
pops up in Dossier. Open questions such as “Why us?” can be drafted by an AI, see `docs/ai.md`.

## Settings

`settings["apply"] = {"on": false, "pick": false, "others": false, "min_score": 70, "daily": 10, "wait_days": 15}` (daily 1 to 50, min_score 0 to 100, wait_days 0 to 90)

- `on`: send the jobs in Ready to send. Off by default. Turning it off stops everything, including a form that is being filled but not yet sent.
- `pick`: also choose jobs from Inbox and Shortlist with score >= min_score, write the letter and approve them. Never a blocked job, never one whose letter has `unsupported_claims`, only jobs that have a supported form.
- `others`: also apply on sites other than Greenhouse, Lever and Ashby. Works only when the person also allowed the extension to use all sites, in its popup.
- `wait_days`: with `pick`, no second job at a company that got an application, or has one under way, in the last so many days. 0 is no wait. Jobs the person approved always go.
- `daily`: most submissions per local calendar day. `applied`, `submitting` and `unsure` all count.

- `browser`: `own` (the default) or `mine`. Which browser is given work, see [own-browser.md](own-browser.md). Where the app's own browser doesn't exist or can't start, the extension gets it.
- `mode`: `check` (the default) or `send`. See “Two ways to apply”.

## Two ways to apply

- **`check`**: the extension opens a form, fills in what it can and leaves it to the person, who presses submit. It never calls `submitting` and never presses a button that moves
  the form on. The task has `check: true`. Works on any site the browser allowed, without `others`. `pick` does nothing here. At most 5 forms are open at a time.
  - `assist` {job_id, run, fields, builtin, drafted} -> `{"values", "files", "guesses"}` or `{"tasks"}`. `assist_form` in `apply.py` uses the looser matching of `core.match_fields`
    for the guesses. Consent, permits, pay, private and secret matters are never guessed. It also works later on a form that is still open (Fill this page).
  - `result` with `needs_you`/`check` when the form is ready. `finished` when the site confirms it. `closed` when the tab goes first: that becomes `unsure`.
  - At most three guesses are filled in on one form (`MOST_GUESSES`), required fields first and the surest first. The other fields are left to the person. Answers an AI wrote (`drafted`) come on top of those.
  - `bar.js` draws the bar on the page, and over the form a panel with each guess in full, to keep or change. Yellow marks a guess, orange with the tag “Needs you” a required field that is empty, until it holds something. “Show me” in the bar goes to the next one.
  - The page says `{dossier: "begin"}` when the person starts, so that the first form comes to the front. Otherwise a notification is shown.
- **`send`**: everything else in this file. Stricter matching, and Dossier presses submit.

## On a job's page: `spot.js` and the `here` route

When the person opens a page with one job and an Apply button or a form, the extension shows a card with “Apply for me”, “Save job” and “Not now”.

- It looks on the four application sites, and on any other site when the person allowed that in the popup. Never on the sites in `NEVER`, and never in the app's own browser.
- On other sites the page needs the `JobPosting` mark for search engines, a form that asks for a resume, or an address that points at a job next to a single Apply button.
- `/api/ext/apply/here` {title, company, url, location, job_type, posted, description, at} -> `{"show", "spot", "sent", "maybe", "ready", "score", "blocked", "send", "auto"}`. `at` is the address of the page. Nothing is kept.
- The same with `begin: true` saves and approves the job, and answers `{"task"}` like `next`, or `{"tasks"}` with AI work to do first. It also works while auto-apply is off: the form is then
  left to the person, as in `check`. Dossier presses submit only when auto-apply is on with mode `send`. `sure: true` is needed when a form for the job was open before (`maybe`), `asked: true` when `spot` is `off`.
- The work happens in the person's own tab, which is never closed. A pointer (`pointer.js`) goes to each field before it is filled in, and the card has a Stop button.
- When the person goes on to another page in that tab, the run ends as if the tab was closed.
- `settings["apply"]["spot"]`: `show` (the default), `auto` or `off`. `auto` also starts by itself, 5 seconds after the card came up, for a match of `min_score` or more. Only on
  the four application sites: any other page could pose as a job to collect somebody's details.

## Jobs from job boards: `app/finder.py`

Many boards want an account before they show the way to the form. The finder looks the company up by name on the public lists of Greenhouse, Lever, Ashby and Workable, and
takes a job when the title is the same and at least 30% of its text is too. The address goes into `jobs.form`, which `apply_url` uses when the job's own address is no form.
It runs in the background, 150 companies at a time, best matches first, and each company once a week (table `looked`). On 28 December 2026 it found the form of 18 out of 42 random jobs.

## Supported forms

Greenhouse, Lever, Ashby and Workable application pages, and with `others` on any other site, see below. `apply_url(job, boards)` in `app/apply.py` returns the form address or None:

- `https://(boards|job-boards)(.eu)?.greenhouse.io/<board>/jobs/<id>` as is.
- A Greenhouse job on a company's own site (source "Greenhouse", id in `gh_jid=` or at the end of the path): `https://job-boards.greenhouse.io/embed/job_app?for=<board>&token=<id>`, where board is the saved Greenhouse board whose name matches the company.
- `https://jobs.lever.co/<co>/<uuid>` gives `/apply` added. `https://jobs.ashbyhq.com/<co>/<uuid>` gives `/application` added.
- https only, exact host allowlist, tracking parameters dropped. Everything else is None and is never opened by the extension.

## Other sites

`applyqueue.form_url(app, job)` is `apply_url`, or else the job's own page when `others` is on and allowed. `other_url` refuses http, ports,
IP addresses and the sites in `NEVER` (LinkedIn, Indeed and others), a list that `background.js` repeats.

- The task has `other: true`. The extension looks for the form itself (`reach`): an embedded Greenhouse, Lever or Ashby form, the one Apply link or
  button, or a button the AI picks. Four steps at most. Several Apply links to different places stop it.
- The form has to name the job, stay on one site, and ask for a resume before anything is sent.
- `submitting` and `result` carry `url`, where the form really was. The guard against sending twice looks at that address.
- With 10 applications waiting for the person, “Choose jobs by itself” leaves other sites alone.

## Handing over to the person

- A CAPTCHA next to the form: everything else is filled in first, then `result` has `filled: true`, and the tab stays open.
- Every tab left open is watched. When the site confirms the application, the extension calls `finished` `{job_id, run}` and Dossier marks it as sent.
- The page can bring that tab up: `postMessage({dossier: "show", job_id})`, answered with `{dossier: "shown", ok}`.
- Pairing without copying a code: `{dossier: "hello"}` and `{dossier: "pair", token}`, see `extension/pair.js`.

## Table `applications`, one row per job

`job_id INTEGER PRIMARY KEY, state TEXT, run TEXT, reason TEXT, detail TEXT, questions TEXT (JSON), url TEXT, attempts INTEGER, created_at, updated_at, submitted_at`

| State | Meaning |
|---|---|
| queued | waiting its turn |
| filling | the extension has the form open |
| submitting | permission to press submit was given |
| applied | the site confirmed it. The job moves to Applied |
| questions | required questions need an answer from the person. Answering all of them queues it again |
| needs_you | something only the person can do. `reason` is one of captcha, login, code, closed, no_form, no_resume, rejected (the form showed errors), too_slow, tab_closed, error |
| unsure | submit was pressed but no confirmation was seen. NEVER retried automatically |

A `filling` row older than 10 minutes goes to needs_you/too_slow. A `submitting` row older than 5 minutes goes to unsure. A job already in Applied or later is never queued. At most one row is filling or submitting at a time.

## Extension routes: POST, header X-Dossier-Token, JSON

- `/api/ext/apply/next` {} -> `{"task": null, "why": "off|limit|empty|busy"}` or `{"task": {"job_id", "run", "url", "title", "company"}}`. Queues new jobs, then claims one and sets filling. `run` is a fresh random id. A wrong or old `run` on any route below gets 409.
- `/api/ext/apply/match` {job_id, run, fields} -> `{"values": {id: string or [strings]}, "files": {id: "resume" | "letter"}, "questions": [...]}`. When `questions` isn't empty the server has already set state questions, and the extension closes the tab without submitting.
- `/api/ext/apply/file` {job_id, run, kind} -> `{"name", "type", "data": base64}`, or 404.
- `match` can answer `{"tasks": [...]}` instead: AI work to do first (`docs/ai.md`). Then `match` again with the same fields and `drafted: true`. `builtin` lists the AIs that the browser has ready.
- `/api/ext/apply/next` takes `{others}` and can answer `{"task": null, "why": "writing", "tasks"}`: a letter and a resume to write before a chosen job goes. Then `next` again.
- `/api/ext/apply/button` {job_id, run, purpose: "open" | "next", texts, builtin} -> `{"tasks"}`, one or none. Its result is `{"text"}` of the button to press.
- `/api/ext/apply/submitting` {job_id, run} -> `{"ok": true}`, or 409 when auto-apply was turned off, the limit was reached or the run is old. MUST succeed right before submit is pressed. Works once per run.
- `/api/ext/apply/result` {job_id, run, result: "applied" | "needs_you" | "unsure", reason, detail} -> {}. After submitting, a reported needs_you is accepted only with reason rejected, captcha or code. Any other failure after submitting becomes unsure.

Field sent by the extension: `{"id", "label", "type", "required": bool, "multiple": bool, "options": [text], "accept"}`.
`hint` is the field's autocomplete attribute, if it has one. type is one of text, email, tel, url, number, date, textarea, select, combobox (custom dropdown), radio, checkboxes (a group), checkbox (one box, label is its full text), file.

Question sent back: `{"question", "type", "options", "multiple", "consent": bool}`, and with an AI draft also `draft` and `doubts`.

## Matching rules (`plan_form` in `app/apply.py`)

- Uses the profile fields and saved answers through the existing helpers in `core.py`. Passwords, card numbers, ID numbers and similar are never filled or saved. If one is required: needs_you/error.
- Optional and unknown: left empty, not asked.
- Required and unknown: a question.
- Consent boxes ("I agree", privacy notice, terms): never ticked on the app's own judgement. Required ones become a question with consent true and options Yes and No, showing the full text. A Yes is reused only for exactly the same text. No means needs_you.
- Demographic questions (gender, race, disability, veteran and similar): only a saved answer to a closely matching question is used. Never inferred.
- Files: resume or CV gives `resume`, cover letter gives `letter`. Any other required file is a question that can't be answered in the app, so needs_you.
- Resume file: `app.resume_file(job_id, "pdf") -> (name, mime, bytes)` when the App has it (another thread builds it; it only answers for Ready to send jobs, and may return a DOCX, so its name and mime are passed on unchanged). If it is missing or fails, a PDF the person uploaded (`PUT /api/apply/resume` {name, data: base64}, kept in the data folder), otherwise needs_you/no_resume. It freezes the resume on approval, so auto-apply approves through the same `App.approve` as the Approve button.

## Schools and past jobs (`app/history.py`)

- `match` and `assist` also get `around`: `{id, type, label}` of every field on the page, in order. "Start date" means nothing by itself, so the fields around it decide.
- A school is School with a degree, subject or end date next to it. A past job is Company and Title with an end date or "I currently work here". The same question again starts the next one. Anything less is left alone, because it may be a reference or the day the person could start.
- Row 1 of the form is row 1 of the profile. A question the profile can't answer is asked with its number, "Company name (past job 3)".
- Certificates in the education list aren't schools.
- The profile has months at most. Where a form wants a day, the background asks, and in check mode the first of the month is a marked guess.
- `format` on a text field is its date layout, such as DD/MM/YYYY.

## App routes: header X-Dossier: 1

- `GET /api/apply` -> `{"settings", "sent_today", "extension": {"seen_at", "ok"}, "resume": {"kind": "tailored" | "uploaded" | "none", "name"}, "items": [{"job_id", "title", "company", "url", "state", "reason", "detail", "questions", "updated_at", "submitted_at"}]}`, newest first, waiting ones on top. `ok` means seen in the last 2 minutes.
- `PUT /api/apply/settings` {on, pick, min_score, daily, wait_days}
- `PUT /api/apply/resume` {name, data} and `DELETE /api/apply/resume`. PDF only, starts with %PDF, at most 5 MB.
- `POST /api/apply/<job_id>/answers` {answers: [{question, answer}]}: saves them in Saved answers and queues the job again when none are left.
- `POST /api/apply/<job_id>/retry` (needs_you only; from unsure it needs {"not_sent": true}), `/sent` (needs_you or unsure: mark as applied), `/skip` (drop it, job goes to Skipped).
- `GET /api/state` also returns `"apply": {"on", "waiting", "active": null or {"job_id", "title", "company"}, "extension_ok"}`. `waiting` counts questions, needs_you and unsure.

## Details settled while building

- An answer to a question with `multiple` true is one string with one chosen option per line.
- `submitted_at` is set when permission to submit is given. A reported `rejected` clears it, because the form showed errors and nothing was sent. For needs_you with reason captcha or code it stays set, and then `/retry` also needs `{"not_sent": true}` (otherwise 400), because the application may have gone through. The interface shows the same "I checked, it wasn't sent" tick for every waiting item that has `submitted_at`.

- Answers about sponsorship or work permits without a named country, on-site work, salary without a currency, and similar are kept for one job: the saved question ends with "(Title at Company, place)". An amount per month is never used for a question about a year.
- `submitting` puts the job back in line when the letter, profile, answers or uploaded resume changed while the form was open.
- `match` answers 409 with the reason when it ends in needs_you. `submitting` is refused unless `match` succeeded for that run.
- Restoring a backup turns auto-apply off, and forms that were open in the backup become unsure.
- Automatic picking waits while `GET /api/state` says `rescoring`.

## Safety

Real applications are only sent when the person has turned this on. Tests use sample forms on this computer, never a real employer.
