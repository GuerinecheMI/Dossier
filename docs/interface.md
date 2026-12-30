# The interface

Plain HTML, CSS and JavaScript modules in `static/`. No packages, no build step, nothing loaded from outside, no inline
scripts or styles. Screens use hash addresses (`#/jobs/inbox/12`), so the same files can later run inside a browser extension.

## Routes the interface needs

These sit next to the routes that were already there. Everything under `/api/` needs the header `X-Dossier: 1`.

**A job row** is what every list returns: `id, source, title, company, location, job_type, posted, score, blocked, status,
approved_at, applied_at, created_at, logo, pay, gist, skills`. `logo` is a path such as `/logo/3f9a0c.png`, or `""`. `pay` and `gist`
(one line about the work) are taken from the post by `app/brief.py` and are `""` when it doesn't say. `skills` are the ones the person shares with the post.

| Route | What it does |
|---|---|
| `GET /`, `/css/*`, `/js/**`, `/icon.svg`, `/app.webmanifest` | Any plain file inside `static/`, by its own path. Nothing outside it |
| `GET /logo/<name>` | A cached company logo. Only PNG, JPEG, GIF or WebP, never SVG |
| `GET /api/jobs?folder=all&q=words&limit=30` | Searches every job, whatever its status. `limit` works for every folder, 20000 at most |
| `GET /api/applications` | `{"jobs": [...]}`: every job in shortlist, ready, applied, interview, offer and rejected. Rows also have `moved_at` (time of the last entry in its history) and `noted` (true when it has notes). Newest move first |
| `GET /api/today` | See below |
| `GET /api/jobs/<id>` | The whole job. `brief` is what the Summary tab shows: `{pay, years, duties, needs}` |
| `GET /api/state` | Also has `gaps`: `{needed, asked}`, what the profile lacks before anything can be sent, and the usual form questions without an answer. Decided in `app/complete.py` |
| `GET /api/about` | A headline, summary and introduction put together from the profile, without AI. Saves nothing |
| `POST /api/jobs/bulk` `{ids, status}` | Moves up to 20000 jobs, with the same rules as one job. Returns `{"moved": n, "undo": token}`. Jobs that are gone are left out |
| `POST /api/undo` `{token}` | Puts the jobs of that move back exactly as they were: status, letter, approval and sent dates, history. Returns `{"restored": n}`. An unknown or used token gives 410 |
| `POST /api/jobs/<id>/status`, `/approve` | As before. The reply also has `undo`, a token for `/api/undo` |
| `GET /api/next` | What Start applying would send: `{jobs, total, left, daily, sent_today, on, every_day}`. Approved jobs first, then the shortlist, then the best new ones, with their letters. Changes nothing |
| `POST /api/start` `{ids, drop, every_day}` | Approves and queues exactly these, in this order, and turns auto-apply on. Returns `{approved, undo}` |
| `GET /api/jobs/<id>` | Also has `terms`: `{pay, hours}`. `pay` is `{low, high, currency, period, quote, hour: [low, high], week}`. `hours`, for remote jobs, is `{from: "post" or "place", zones: [{name, zone}], band, give, needs, window, quote}`. Each is null when there is nothing to say. The browser works out the overlap, because it knows the person's clock and summer time |
| `GET /api/jobs/<id>/prep` | `{questions: [{q, group, points, why, note}], ask, ai, has_profile}`. `PUT` with `{q, note}` keeps a note |
| `/api/replies` | Employers' answers. See [replies.md](replies.md). `GET /api/state` has `replies`, the number of unread ones |
| `GET /api/suggest` | Job titles, regions and kinds of work that fit the profile |
| `POST /api/setup/watch`, `GET /api/setup/watch` | Looks for a new LinkedIn PDF in Downloads, for 15 minutes and only after the person asked. `{stop: true}` ends it |
| `POST /api/practice` | Opens an empty practice copy on another port and returns its `{url}`. It can't see the real data, never sends anything, and is deleted when it's closed or left alone for two hours |

`GET /api/today` returns:

    {"strong": [rows],            open Inbox jobs scoring 60 or more, newest first, then best, 8 at most
     "strong_total": 13,
     "letters": [rows + "letter", "claims"],   Shortlist jobs that have a letter, oldest first, 5 at most
     "letters_total": 3,
     "ready": [rows],             Ready to send, oldest approval first, 5 at most
     "quiet": [rows + "days"],    Applied, and nothing in the history for 10 days or more, longest first, 5 at most
     "interviews": [rows],        Interview, newest move first, 5 at most
     "read": 980,                 every job Dossier has kept
     "read_week": 214,            the ones added in the last 7 days
     "sent": [{"week": "2026-12-21", "n": 2}]}   applications sent per week, the last 8 weeks, oldest first. Weeks start on Monday

## Building screens

- `js/main.js` is the frame. Screens are `js/screens/<name>.js`: `export default {title, cls?, async open(root, args) {...}}`. `cls: "fixed"` means the screen scrolls its own panes. `open` may return `{args(next) -> true when it dealt with a new address, close(force) -> false to stay, dirty() -> bool}`.
- `js/lib/dom.js` h(tag, props, ...kids), swap, icon(name), $, $$, memory, later (debounce). Everything goes in as text. `js/lib/ui.js` toast, guard, dialog, ask, menu, menuButton, field, read, toggle, choice, chips, empty, waiting. `js/lib/api.js` get, post, put, api. `js/lib/store.js` state, refresh, subscribe, profile, saveProfile. `js/lib/format.js` dates, places, STAGES. `js/parts/job-bits.js` logo, row, score. `js/parts/moves.js` move, moveMany, approve, undo: they show the message with Undo and fire `dossier:moved`.
- Colours, type and radii come from the variables in `css/base.css`, components from `css/parts.css` (.btn, .btn.key, .page, .panel, .grid, .savebar, .tag). No other colours.
- `js/parts/whole.js` wholeProfile() asks for what the profile lacks and is called before anything is approved or sent. The program refuses to turn auto-apply on without it too. `js/parts/ai-setup.js` aiNote() is the line that says no AI is set up, offerAi() the box that sets one up, aiOffered() offers it once. Nothing is chosen for the person.
- `js/screens/today.js` is the dashboard: one scene at a time, with one thing to press. `welcome.js` is the first run. `practice.js` opens a practice copy, `connect.js` connects the extension.
- `js/lib/router.js`: the last page asked for wins. The browser can run an older page's drawing late, so drawing checks that it's still wanted.

## Rules for the look

- One yellow button per screen: the next thing to do. Yellow is never decoration.
- DIN (`--din`) for headings, labels, buttons and numbers. `--ui` for reading.
- No cards inside cards, no soft shadow on everything, no gradients, no capitals for labels, no coloured edge on one side of a box, no middle dots, no arrows in button text, no emoji, no em dashes.
- Plain words, sentence case. A button says what it does and the message afterwards uses the same word. Empty screens say what to do next.
- Works from 360 to 1920 wide, with the keyboard, in light and dark, and with reduced motion.
