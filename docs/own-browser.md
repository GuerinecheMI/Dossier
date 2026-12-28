# The app's own browser

Dossier comes in two forms that share their code:

| | App | Extension |
|---|---|---|
| What you install | Dossier, with `setup.bat` or `run.sh` | The extension, in the browser you use |
| Where forms open | In tabs of a window that Dossier opens itself | In tabs of your own browser |
| Works while you do something else | Yes, also when no browser is open | While your browser is open |

This page is about the app. It needs Chrome, Edge, Brave or Chromium on the computer, and Windows always has Edge. Nothing has to be added to it.

## How it works

`app/browser.py` starts the installed browser with a profile of its own in `data/browser/profile`, so your everyday tabs, sign-ins and history stay out of it. It then loads a copy of the
`extension/` folder into that window over the browser's DevTools pipe (`Extensions.loadUnpacked`). From there the same `background.js`, `form.js` and `bar.js` do the work as in the extension release, through
the same `/api/ext/` routes. There is no second form filler.

- The pipe is a private connection between the two programs. No port is opened, so other programs and websites can't use it.
- The pipe opens, shows and closes tabs and passes messages to Dossier's own page. It isn't used on job sites.
- The copy differs in three places: the port, `"version_name": "app"` in the manifest, and permission for all https sites, because this browser is only for applications. Which sites are really opened is still up to the settings and the lists in `app/apply.py` and `background.js`.
- It has a pairing code of its own. Only the browser chosen in Settings, **Where forms open**, is given work. The other one gets `why: "elsewhere"`.
- The downloaded AI model runs in this window too, and is kept in its profile.

## When it opens and closes

- When you open Dossier, its page is the first tab of that window.
- With auto-apply on and **In the background** chosen, it opens by itself, minimized, as soon as there is something to send. That also works right after Windows starts.
- With **I check and submit**, it opens when you press the button, never by itself.
- A window that Dossier opened by itself closes after 5 minutes without work, unless a form in it is waiting for you.
- If you close it, it stays closed for a minute. A form that was still being filled in goes back in line, and after three tries it comes to you.
- Stopping Dossier closes it.

If it can't start, for example because a company's policy blocks extensions, Settings says so and the extension in your own browser can be used instead.

## What stays yours

CAPTCHAs, sign-ins, emailed codes and questions Dossier can't answer come to you, in the open tab or in Dossier. A browser that a program started tells websites so (`navigator.webdriver`), and Dossier doesn't hide it. Some sites may therefore ask for a CAPTCHA more often than in your own browser. If one keeps doing that, use **My browser**.

## Routes: header X-Dossier: 1

- `POST /api/browser/open` {path}: starts it if needed and brings Dossier's page to the front. `path` starts with `#/`.
- `POST /api/browser/begin`: the person pressed the button, so look for work now.
- `POST /api/browser/show` {job_id} -> `{"ok"}`: brings up the tab left open for that application.
- `apply.own` in `GET /api/state`, and `own` in `GET /api/apply`: null, or `{"name", "running", "error", "used"}`.

Only `dossier.py` creates it (`app.browser`). The practice copy, the demo and the full extension run without.

## Testing

`python tests/browser/own_browser.py [path of a browser]` starts the real program with an invented person, lets it start the browser, and applies on the sample forms. Every address leads to a small server on the same computer.
`DOSSIER_BROWSER` names the browser to use, or `none`, and `DOSSIER_BROWSER_ARGS` adds switches to it. Both are meant for tests.
