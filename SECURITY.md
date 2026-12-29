# Security

Dossier holds your work history and contact details, and it can send applications in your name. If you find a way to misuse that, thank you for telling us before you tell everyone else.

## Report a problem privately

1. Open the [Security tab](https://github.com/GuerinecheMI/Dossier/security) of this repository.
2. Press **Report a vulnerability** and describe what you found. Only you and the people who look after Dossier can read it.

If the button isn't there, open a normal issue that says only that you have a security problem to report, without any details, and we'll find a private way to talk.

Dossier is looked after in spare time, so we can't promise how soon you'll get an answer.

These things help the most:

- What someone could do with the problem, and what they need for it: a job post, a website you visit, or access to your computer.
- The steps to make it happen again. A small sample page or job post is ideal.
- Whether you use the app or the extension, which version, and your system and browser.
- Which AI you had chosen, if it plays a part.

Please use invented data, and leave out your own profile, database, backups and keys, also in pictures. `python tests/demo.py` starts Dossier with an invented person. Please don't try things out on a real employer's form.

## Which versions get fixes

The newest one on the [releases page](https://github.com/GuerinecheMI/Dossier/releases). Dossier is in beta and older versions aren't repaired. A fix is in the source code first and then in the next release. Dossier doesn't update itself, so look there now and then.

## How Dossier protects you

| Part | What protects it |
|---|---|
| The app | It listens on `127.0.0.1`, which other computers can't reach, and turns away requests that come from other websites. |
| The app's own browser | It has a profile of its own, apart from your everyday tabs and sign-ins. Dossier steers it through a private pipe, without opening a port. This browser may work on any https site, because it's only used for applications. |
| The extension that works with the app | It has to show a pairing code before the app answers it. It works on four application sites, and on others only if you allow it. |
| The full extension | It listens on no port. The program runs inside the extension, and your data is in the extension's own storage. It may read the job sites it knows, and asks before it works on others. |
| The Windows installer | It needs no administrator rights. The Python inside it comes from python.org and is checked against a fixed checksum when the installer is built. |
| Your own AI relay | It answers only to your access code, stays closed until you set one, and stores nothing. |
| AI keys | A key goes only to the company it belongs to, or to your own relay, and never follows a redirect to another address. Keys aren't shown again and aren't part of a backup. |

Job posts, web pages, the downloaded company database and AI replies all come from outside, so Dossier trusts none of them. They are shown as plain text. An AI can suggest which button opens a form or its next step, but Dossier refuses a button that sends, signs in, pays or agrees.

More about each part is in [the app's own browser](docs/own-browser.md), [the full extension](docs/full-extension.md), [the installer](docs/installer.md), [the relay](relay/README.md) and [privacy](PRIVACY.md).

## What to report here

Anything that breaks one of the promises above, for example:

- A website that can read your data or give Dossier orders.
- A job post, a form or an AI reply that runs code, or makes Dossier send something you didn't allow.
- A key, an access code, a pairing code or part of your profile that ends up where it shouldn't.
- A way to use someone's relay without the code.
- A release file that holds something other than what this repository builds.

## What we already know

These don't need a private report. Ideas for improving them are welcome as normal issues.

- **Other programs on your computer.** The app can't tell them from your browser, so while it runs, a program on the same computer can ask it for your data. That includes programs of other people signed in to that computer.
- **The data isn't encrypted.** Your profile, applications and AI keys can be read by anyone who can open your files. Disk encryption helps if your computer is lost or shared.
- **The installer isn't signed.** Windows warns about it, because a certificate costs money every year. Download it only from the releases page.
- **The AI you choose.** What OpenAI, Anthropic or Cloudflare does with a text is up to their terms. A clumsy or wrong text is a normal bug.
- **Problems in Chrome, Edge, Windows or a job site.** Please tell the people who make them. If Dossier makes such a problem worse, do tell us.

A form that is filled in wrongly, or a page that isn't read, is a [normal issue](https://github.com/GuerinecheMI/Dossier/issues/new/choose).
