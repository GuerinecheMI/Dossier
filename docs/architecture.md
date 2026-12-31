# Architecture

Two parts:

- **The program** (`dossier.py`, `app/`) in Python, standard library only. It keeps the data in SQLite, reads job sites, makes letters and resumes, decides what goes into a form, and serves the interface on `127.0.0.1:8765`.
- **The extension** (`extension/`) in plain JavaScript, for Chrome and Edge. It opens forms, reads their fields, fills them in and reports back. It also runs the AI in the browser.

There are no packages and no build step.

The **full extension** is a second way to install the same code: the program runs inside the extension, and nothing else is needed.
See [full-extension.md](full-extension.md).

```mermaid
flowchart LR
  sites[Job sites and careers pages] --> program[Program: finds, scores, writes, decides]
  companies[Company database on GitHub] -- once a day --> program
  program <--> interface[Interface at 127.0.0.1:8765]
  program <--> extension[Browser extension]
  extension --> form[Application form]
  program -. optional .-> online[Your key, your relay or Ollama]
  extension -. optional .-> browser[Chrome's AI or the downloaded model]
```

## Files

| File | Job |
|---|---|
| `dossier.py` | Starts and stops the program |
| `installer/windows/dossier.iss`, `tools/build_installer.py` | The Windows installer. See [installer.md](installer.md) |
| `app/core.py` | Text cleaning, scoring, letters, matching form fields. No network, no database |
| `app/sources.py`, `app/feeds.py` | The list of job sites and their parsers |
| `app/boards.py` | Careers pages: the systems they use and how each is read |
| `app/companies.py` | Which careers pages to read: the database from GitHub, and the pages found in this copy's own jobs. See [companies.md](companies.md) |
| `tools/find_companies.py`, `.github/workflows/companies.yml` | Make that database, every day on GitHub |
| `app/reader.py` | Reads addresses politely: one request at a time for each site, half a second apart |
| `app/skills.py` | The skills list, and reading what a post asks for |
| `app/brief.py` | What a post says about pay, the work and what they ask for, for the job list and the Summary tab. No AI |
| `app/complete.py` | What a profile needs before anything is sent, and a plain headline, summary and introduction |
| `app/resume.py`, `app/pdf.py`, `app/docx.py` | A resume for each job. See [resumes.md](resumes.md) |
| `app/polish.py` | The score of a resume, and suggestions to accept or decline. See [resumes.md](resumes.md) |
| `app/terms.py` | Pay and working hours, read from a post |
| `app/prep.py` | Interview questions, with what the profile can answer |
| `app/replies.py` | Employers' answers from the person's mailbox. See [replies.md](replies.md) |
| `app/apply.py`, `app/facts.py` | Which answer goes into which field. Plain functions |
| `app/applyqueue.py` | The auto-apply queue, its limits and its off switch. See [auto-apply.md](auto-apply.md) |
| `app/browser.py` | The app's own browser window. See [own-browser.md](own-browser.md) |
| `app/finder.py`, `app/trail.py` | From a listing to its form. See [finding-forms.md](finding-forms.md) |
| `app/writer.py`, `app/ai.py` | What an AI is asked and how its reply is checked, then who does the work. See [ai.md](ai.md) |
| `app/newcomer.py`, `app/suggest.py` | The first run, and titles and regions that fit a profile |
| `app/desk.py` | What the interface needs: today, applications, bulk moves and undo |
| `app/db.py`, `app/server.py` | Storage, backup and restore. The local web server, its routes and access checks |
| `static/` | The interface. See [interface.md](interface.md) |
| `app/companion.py`, `extension/linkedin.js`, `extension/companion.*` | The LinkedIn side panel. See [companion.md](companion.md) |
| `extension/background.js` | Runs auto-apply |
| `extension/spot.js`, `extension/pointer.js` | The card on a job's page that offers to apply, and the pointer that shows what Dossier fills in |
| `extension/form.js`, `extension/page.js`, `extension/bar.js` | Read and fill a form, fill by hand, and the bar on a form you check |
| `extension/link.js` | How the extension reaches the program: on this computer, or inside itself |
| `extension/engine/` | Runs `app/` inside the full extension. See [full-extension.md](full-extension.md) |
| `extension/pair.js` | The link between Dossier's page and the extension |
| `extension/cv/` | Makes a profile from GitHub, LinkedIn's PDF or an old resume. Shared with the interface |
| `extension/ai/` | The AI in the browser. `engine.js` is shared with the interface, `llama/` is wllama |
| `relay/` | The optional Cloudflare relay |
| `skill/`, `tools/build_skill.py` | Dossier as a skill for Claude. See [skill.md](skill.md) |
| `tests/`, `tools/` | Tests, and scripts for maintainers |
| `data/` | Your personal data. Never in git |

## How a job moves

Inbox, Shortlist, Ready to send, Applied, Interview, Offer. Rejected and Skipped are side exits. Office jobs in other countries, and jobs with a word you excluded, go to "Not open to you". Editing an approved letter sends the job back to the Shortlist.

## Scoring

`score_job` in `app/core.py` looks at the kind of work, the skills a post requires, level, language, country and terms, and gives 0 to 100 points. Each job lists the points it got and why.

## Job sites that were left out

Checked on 28 December 2026. SmartRecruiters, Akhtaboot, UNjobs and FaroJob: their robots.txt says no. SimplifyJobs and CryptoJobsList: the data may not be reused. ReliefWeb and France Travail: they need registration. Bayt, Forasna, NaukriGulf and Workday: they block programs or don't answer. Tanitjobs and MyJobMag: office jobs only. Emploitic and Ouedkniss: no feed.
