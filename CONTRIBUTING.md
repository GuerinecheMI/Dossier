# Contributing

Thank you for helping. Bug reports, job sites, careers pages and better wording are as welcome as code.

## Good first contributions

- **Add a company:** one line in `app/companies.py`.
- **Add a job site:** a parser in `app/feeds.py` and a test in `tests/test_feeds.py`. Check that its robots.txt and terms allow it, and credit the site.
- **Report a form that isn't filled in:** use the issue template. The question's exact wording is what helps most.
- **Try an AI:** say which one, on what computer, and how the writing was.

For anything large, open an issue first so we can agree on the direction.

## Run it from the source

```
git clone https://github.com/GuerinecheMI/Dossier.git
cd Dossier
python tests/demo.py
```

That starts Dossier with an invented person and invented jobs, on a port of its own. `python dossier.py` starts the real one, and keeps its data in `data/`, which git ignores.

For the program there is nothing to build. The [full extension](docs/full-extension.md) is put together by `python tools/build_extension.py`. After changing Python, restart. After changing the interface, reload the page. After changing the extension, reload it at `chrome://extensions`.

## Tests

| Command | What it covers | Time |
|---|---|---|
| `python -m unittest discover -s tests -t .` | The program | 2 minutes |
| `node --test tests/cv/cv.test.mjs` | Reading old resumes | Seconds |
| `node --test relay/worker.test.mjs` | The relay | Seconds |
| `node tests/browser/test_extension.js` | The extension on sample forms | 3 to 7 minutes |
| `node tests/browser/test_real_server.js` | The extension with the real program | 3 to 5 minutes |
| `python tests/browser/own_browser.py` | The app with its own browser. Needs Chrome or Edge, and openssl | 5 minutes |
| `node tests/browser/test_ai_settings.js` | The AI choices, with a tiny model | 1 minute |
| `node tests/browser/test_full_extension.js` | The full extension, after `python tools/build_extension.py` | 1 minute |
| `FULL=1 node tests/browser/test_real_server.js` | Sample applications with the full extension | 3 minutes |

The first three run on every pull request. The browser tests need [Playwright](https://playwright.dev) with its Chromium:

```
npm install --no-save playwright
npx playwright install chromium
```

Two more need a program running beside them, and their first lines say how: `tests/browser/interface.cjs` and `tests/browser/firstrun.cjs`.

Tests never send anything to a real employer. The sample forms are in `tests/forms/`.

## Rules

These are what make Dossier safe to use, so a change that breaks one won't be merged.

1. **Never guess a fact.** A required question that the profile and the saved answers can't answer goes to the person. Consent boxes are ticked only on the person's own Yes to that exact text.
2. **Never invent.** No skill, employer, number or date that isn't in the profile. The checks `unsupported_claims` and `writer.problems` stay on.
3. **Sending is off until the person turns it on**, has a daily limit, and never sends one posting twice.
4. **No CAPTCHA solving, no stored job-site passwords, no automation of a logged-in LinkedIn or Indeed account.**
5. **AI stays optional.** Every feature has to work, or step aside clearly, without one.
6. **Local only.** Listen on `127.0.0.1`, keep the Host, Origin and pairing checks, and add no analytics, outside fonts or scripts.
7. **Job posts are untrusted text.** Show them as text, never as HTML, and ignore instructions inside them.
8. **Respect the sites.** Follow robots.txt, read slowly, credit each site and link to the original post.
9. **No packages** unless one clearly earns its place. The program uses only Python's standard library.

## Style

- Write a failing test before fixing a bug.
- Match the code around you. Comments say why, not what.
- In the interface: plain words, sentence case, no emoji. More in [docs/interface.md](docs/interface.md).

## Pull requests

- One subject for each pull request, with a short text on what changes for the user.
- Say which tests you ran. For a change you can see, add a picture made with `tests/demo.py`.
- **Never include real personal data:** no database, profile, resume, key or application, also not in pictures or tests. Use invented people and `example.com` addresses.

Your contribution is published under the project's [MIT license](LICENSE).
