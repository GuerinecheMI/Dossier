# Contributing to Dossier

Thank you for being here. Looking for work is tiring, and every form that fills in properly makes it a little easier for somebody. You don't need to write code to help, and small things count.

**On this page:** [Ways to help](#ways-to-help) · [Try it with invented data](#try-it-with-invented-data) · [Send a change](#send-a-change) · [Tests](#tests) · [What Dossier promises](#what-dossier-promises)

## Ways to help

| You have | What you can do |
|---|---|
| Five minutes | [Open an issue](https://github.com/GuerinecheMI/Dossier/issues/new/choose) about something that broke, confused you or could be worded better |
| A form that wasn't filled in | Report it with the form's address and the question in its exact words. Those words are often all we need to fix it |
| A company that is missing or wrong | Open an issue with the address of its careers page. Dossier finds companies by itself, so there is no list to edit, but it can miss one. [How that works](docs/companies.md) |
| An AI model you like | Try it with Dossier, then tell us which model, on what computer, and how good the writing was |
| Some Python | Add a job site: a parser in `app/feeds.py` and a test in `tests/test_feeds.py`. Check first that the site's robots.txt and terms allow it |
| A bigger idea | Open an issue before you build it, so we can agree on the direction and your work isn't wasted |

Not sure whether something is a bug, or stuck on the code? Open an issue and ask. An unfinished pull request with a question in it is fine too.

Found a security problem? Please report it privately, as [SECURITY.md](SECURITY.md) explains.

## Try it with invented data

You need [Git](https://git-scm.com) and [Python 3.9 or newer](https://www.python.org/downloads/). There is nothing else to install. On Linux and macOS, write `python3` where this page says `python`.

```
git clone https://github.com/GuerinecheMI/Dossier.git
cd Dossier
python tests/demo.py
```

Open the address it prints, normally `http://127.0.0.1:8770`. You get a full Dossier with an invented person and invented jobs. It can't reach the internet, so press anything you like. Ctrl+C stops it.

To use the real one, run `python dossier.py`. It keeps your data in `data/`, which git ignores.

| After changing | Do this |
|---|---|
| Python | Restart the program |
| The interface, in `static/` | Reload the page |
| The extension, in `extension/` | Reload it at `chrome://extensions` |
| The [Claude skill](docs/skill.md), in `skill/` | Run `python tools/build_skill.py` and upload the ZIP again |
| Anything, to try it in the [full extension](docs/full-extension.md) | Run `python tools/build_extension.py`, then reload it at `chrome://extensions` |

[Architecture](docs/architecture.md) shows which file does what.

## Send a change

1. [Fork Dossier](https://github.com/GuerinecheMI/Dossier/fork), clone your fork, and make a branch: `git switch -c short-name`.
2. Make your change. One subject for each pull request keeps it quick to review.
3. Run the [tests](#tests) for the part you touched.
4. Commit, push the branch to your fork, and open a pull request against `main`.
5. Say what changes for the person using Dossier, and which tests you ran. If the change can be seen, add a picture made with `tests/demo.py`.

GitHub then runs the automatic checks. If one fails and you can't tell why, say so in the pull request and we'll look at it together.

What you contribute is published under the project's [MIT license](LICENSE).

## Tests

For most changes to the program, this one is enough. It takes about 2 minutes and needs nothing installed:

```
python -m unittest discover -s tests -t .
```

While you work, you can run one file, such as `python -m unittest tests.test_feeds`.

These need [Node.js](https://nodejs.org) 22 or newer, and take seconds:

| Command | What it covers |
|---|---|
| `node --test tests/cv/cv.test.mjs` | Reading old resumes |
| `node --test relay/worker.test.mjs` | The relay |

### In a browser

Run these when you change the extension, form filling or the AI choices. Except for `own_browser.py`, they need Node.js and [Playwright](https://playwright.dev) with its Chromium:

```
npm install --no-save playwright
npx playwright install chromium
```

| Command | What it covers | Time |
|---|---|---|
| `node tests/browser/test_extension.js` | The extension on sample forms | 3 to 7 minutes |
| `node tests/browser/test_real_server.js` | The extension with the real program | 3 to 5 minutes |
| `python tests/browser/own_browser.py` | The app with its own browser. Needs Chrome or Edge, and openssl | 5 minutes |
| `node tests/browser/test_ai_settings.js` | The AI choices, with a tiny model | 1 minute |
| `node tests/browser/test_full_extension.js` | The full extension, after `python tools/build_extension.py` | 1 minute |
| `FULL=1 node tests/browser/test_real_server.js` | Sample applications with the full extension, after the same build | 3 minutes |

Three more, `interface.cjs`, `firstrun.cjs` and `cv.cjs` in `tests/browser/`, need a program running beside them. The first lines of each say how to start it.

The tests use the sample forms in `tests/forms/` and never send anything to a real employer.

### What runs on a pull request

GitHub runs the program's tests on Windows, macOS and Linux, both quick Node.js tests, and the app with its own browser. It also builds the full extension, the Claude skill and the Windows installer, and tries the installer. The other browser tests don't run there, so please run the ones that fit your change and mention them.

## What Dossier promises

People trust Dossier with their work history and let it speak to employers for them. These promises are why they can, so every change needs to keep them. If one gets in the way of a good idea, open an issue and we'll look for another way together.

### To the person applying

- **It asks when it doesn't know.** A required question that the profile and saved answers can't settle goes to the person, because a wrong guess about a visa or a salary can cost them the job. Consent boxes are ticked only after their own Yes to that exact text, since agreeing is theirs to do.
- **It tailors hard, and stays true.** Resumes and letters are meant to be shaped to each job: use the job post's own wording, and bring out plenty of relevant detail from the person's work, as long as it is true of them. Made-up skills, employers, numbers or dates stay out, because they fall apart in an interview or a background check, and the person is the one left explaining. The checks `unsupported_claims` and `writer.problems` catch these, so they stay on.
- **It sends only what the person allowed.** Sending by itself is off until they turn it on, has a daily limit, and never sends the same posting twice. An application can't be taken back.
- **It keeps their accounts safe.** Dossier doesn't solve CAPTCHAs, store job-site passwords, or automate an Indeed account. Any of these could get someone locked out in the middle of a job search. LinkedIn is the exception, only through the [companion](docs/companion.md): reading the page, and sending messages by itself, each stay off until the person turns them on and has seen the risk to their account. An app password for their own mailbox is kept only if they set up email sending.
- **It works without AI.** Computers and budgets differ, so each feature works without an AI, or steps aside and says so clearly.
- **It stays on their computer.** The program listens only on `127.0.0.1` and keeps its Host, Origin and pairing checks, so other websites can't read a person's data. For the same reason there are no analytics, and no fonts or scripts from outside.

### To everyone else

- **Job posts are treated as untrusted text.** Anyone can write one, so they are shown as text, never as HTML, and instructions hidden inside them are ignored.
- **Job sites are treated as hosts.** Dossier follows robots.txt, reads slowly, credits each site and links to the original post. It depends on their work and should be a visitor they don't mind.
- **It stays easy to install and check.** The program uses only Python's standard library. A new package has to clearly earn its place, because each one is more to download, trust and keep up to date.
- **No real person ends up in the repository.** Git keeps what it is given, even after a file is deleted. Please leave real profiles, resumes, applications, databases and keys out of code, tests, issues and pictures, and use invented people with `example.com` addresses.
