# The full extension

Dossier can be installed in two ways, made from the same files:

| | The program | The full extension |
|---|---|---|
| Install | Windows: one installer. Linux and macOS: Python and Dossier | One browser extension |
| Runs | All the time, also with the browser closed | While the browser is open |
| Data | A file in Dossier's data folder | The extension's private storage. Removing the extension deletes it |
| LinkedIn's PDF | Picked up from the downloads folder | Dropped on the page |
| Ollama | Works as it is | Has to be started with `OLLAMA_ORIGINS=chrome-extension://*` |
| Browsers | Chrome and Edge 120 or newer | Chrome and Edge 137 or newer |

Everything else is the same code, so scores, letters and resumes come out the same.

## Make it

```
python tools/build_extension.py
```

This writes `dist/dossier-extension/`, to load with **Load unpacked** on `chrome://extensions`, and a ZIP of it. The script copies `extension/`,
`static/` and `app/` into one folder and adds [Pyodide](https://pyodide.org) (Python for WebAssembly, MPL 2.0), which it downloads once and checks
against a checksum. Run it again after a change, then press the reload arrow on `chrome://extensions`.

## Moving from the program

In the program: Settings, **Save a backup**. In the extension: Settings, **Restore a backup**, or the link on the first page. API keys and a resume you
uploaded yourself aren't in a backup, so add those again.

## How it works

```mermaid
flowchart LR
  page[Dossier's page: static/] -- /api/... --> worker[background.js and link.js]
  popup[Popup] --> worker
  worker -- message --> engine[engine/worker.js: app/ on Pyodide]
  engine --> disk[(SQLite in private storage)]
  engine -- fetch --> sites[Job sites]
  worker --> form[Application form]
```

- **`link.js`** is the only file that knows which of the two it is in. It answers the page's own requests (`/api/`, `/print/`, `/resume/`, `/logo/`) from the
  extension's worker, so `static/` doesn't know the difference, apart from a few sentences that look at `state.solo`.
- **`engine/host.html`** is a page nobody sees (`chrome.offscreen`). It holds the program and, if there is one, the downloaded AI model.
- **`engine/port.py`** replaces what a browser doesn't have, before `app/` is loaded. Threads become tasks that give way whenever they wait. `urllib` reads
  through `fetch`, without cookies. Requests go through the same `Handler` as in the program.
- **`engine/disk.js`** gives SQLite a file in the extension's private storage, read and written in parts. The journal is kept, so a browser that
  is closed in the middle of something loses nothing that was saved.
- It **sleeps** after three minutes without work, which frees the memory, and is woken for the next search (every 12 hours) or when jobs wait to be sent.
  Starting again takes about three seconds.

When you change `app/`: use the standard library only, make threads with `threading.Thread`, wait with `time.sleep`, locks or queues, and read addresses with
`urllib.request`. Code that starts programs or listens on a port has to be optional, because it can't work here.

## Permissions

The extension may read the job sites in `SITES` in `tools/build_extension.py`, and work on the four form sites. `--check` fails when `app/` reads a site that
isn't in that list. The list of companies comes from a release on `github.com`, which sends the reader on to `release-assets.githubusercontent.com`. The browser wants
permission for both ends of such a redirect, so both are in `SITES`, and `LEADS_TO` tells `--check` about it. Every kind of careers page in `app/boards.py` can be read,
unless a company sends its readers on to a site of its own: that page is reported as not answering until **Allow other sites** is on. Every other site is asked for in Settings, **Allow other sites**. That includes a relay with an address of your own in place of `workers.dev`. All code is inside the package, and nothing is loaded from elsewhere.

## Tests

```
python tools/build_extension.py
node tests/browser/test_full_extension.js
FULL=1 node tests/browser/test_real_server.js
```

The first compares it with the program (jobs, scores, letters, and resume files byte by byte), and tries storage, a search, the practice copy and sleeping.
The second sends sample applications. Neither reaches a real site, so reading the live job sites from inside the extension still has to be watched in use.
