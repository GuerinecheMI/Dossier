# Using Dossier

Everything the interface and the extension do, step by step. To install it, see the [README](../README.md).

## Starting and stopping

On Windows, run `Dossier-Setup.exe` once. It installs Dossier for your user account, adds an icon to the Start menu and the desktop, makes Dossier start with Windows, and opens it. Untick what you don't want. The first time, Dossier asks for your GitHub page, your LinkedIn PDF or an old resume, and fills in the rest from that.

From then on Dossier runs in the background at `http://127.0.0.1:8765` and looks for new jobs every 12 hours. The desktop icon opens it, in a Chrome or Edge window of its own that is apart from your everyday tabs. To stop it, use Stop Dossier in Settings. To update it, run the newer `Dossier-Setup.exe`: your data stays. To remove it, open Windows Settings, **Apps**, **Installed apps**, and uninstall Dossier. It asks whether to delete your data too.

On Linux or macOS, or from the source code, run `python3 dossier.py` (`python dossier.py` on Windows) and close it with Ctrl+C. After changing the code, `python dossier.py --replace` stops the one that is running and starts the new one. If the port is busy, run `python dossier.py --port 8770` (the extension in your own browser only works on 8765).

## Use it

**The short way:** the Today page has one button. It always does the next thing: find jobs, start applying, or answer a question. **Start applying** shows every application first, and nothing goes out until you press Send. **Keep going every day** is off unless you turn it on.

To see Dossier the way a new user does, open Settings and press **Open a practice copy**. It's empty, can't see your data and never sends anything.

**Step by step:**

1. **Profile:** check it first. Every score, letter, CV and form answer comes from it, and nothing is sent until it has your name, email, phone, city, country, skills and a job, project or school. **Write these for me** drafts the headline, summary and introduction from the rest of your profile.
2. **Find new jobs:** happens by itself every 12 hours, or press the button. It reads the job sites listed in Where to look, the careers pages you added there, and those of companies that suit you. Dossier [finds the companies by itself](companies.md).
3. **Jobs:** each one opens on a short **Summary**: the pay, the work, what they ask for and how it fits you. **Post** has the whole text. Then press Shortlist or Skip. The arrow keys move, `a` shortlists, `s` skips, `z` undoes and `x` selects several. Press `?` for all shortcuts and Ctrl+K to find anything.
4. **Shortlist:** the letter is already written. Read it in the Letter tab, edit it, then press Approve.
5. **Ready to send:** with auto-apply on, it's sent for you. Otherwise open the job page, fill in the form, attach your CV, check it and submit.
6. Press **Mark as applied** to track it.
7. **Replies**, on the Applications page: connect your mailbox and employers' answers are listed there. It needs an app password from your email provider. Outlook and Hotmail don't allow it. See [replies](replies.md).
8. **Interview:** the last tab of a job has likely questions, what you can say, and room for your notes.

The Resume tab has a score and suggestions. **Use it** changes the resume for this job only, **Keep mine** turns the suggestion down.

To get a PDF, open the CV or letter, press Ctrl+P and choose Save as PDF.

## Make my CV

Dossier can fill in your profile for you. Press **Make my CV** in the browser extension, or **Fill from GitHub, LinkedIn or a CV** on the Profile page.

- **GitHub:** press the extension's button while you're on GitHub and signed in, and nothing needs typing. Elsewhere, type your GitHub name. It reads your public page: name, bio, place, projects, languages and pull requests merged into other people's projects. No sign-in.
- **LinkedIn:** open your profile, press Resources or More, then Save to PDF, and drop the file on the page. LinkedIn's data export (a zip) works too.
- **An old CV:** a PDF, a Word file or pasted text, in English or French. Scans and locked PDFs can't be read.

The CV appears next to what was found. Untick what isn't right, then save. Nothing already in your profile changes unless you tick it. In the extension you can also print the CV or save it as a PDF, even when Dossier isn't running.

## Auto-apply

There are two ways to apply, and you switch between them when you press Start applying:

- **I check and submit** opens each form in a tab, filled in. Dossier marks what it guessed and what's missing. You press submit, then Next form. It works on most sites with a form.
- **Send in the background** fills in and submits the forms by itself, and asks you only when it has to.

Auto-apply opens the application form in a tab of its own, fills it from your profile and saved answers, attaches the resume made for that job and presses submit. It's off until you turn it on.

- **It works in its own window.** Dossier opens a Chrome or Edge window by itself, minimized, when there is something to send, and closes it when it's done. You don't install anything for that. If a job site wants an account, sign in there once, in that window. To use your everyday browser instead, choose **My browser** in Settings. That needs the extension below, and your browser open.
- **In the background it works with** Greenhouse, Lever, Ashby and Workable forms. For jobs from a job board, Dossier looks for the company's own form there. Turn on “Other sites too” (with My browser, also press Work on other job sites too in the extension), and it also follows the Apply link on other sites and fills in the form it finds. LinkedIn, Indeed and similar sites are never opened.
- **Some job boards let only a person through**, with a free account or a check for robots. Dossier opens the listing in a tab. Sign in or press Apply there, and it fills in the form as soon as the form opens.
- **Forms keep asking the same things.** Say once in Profile, under “What forms keep asking”, where you may work, what pay you accept and when you can start. On forms you check yourself, Dossier fills those in and marks them in yellow.
- **When it needs you**, for a CAPTCHA, a sign-in or an emailed code, it fills in what it can, keeps the tab open and sends a notification. Finish there, and Dossier marks the job as sent.
- **What it sends:** the jobs you approved. You can also let it pick jobs above a score you choose. There's a daily limit, 10 unless you change it.
- **It asks you** when a required question has no saved answer. Answer in Dossier and that application goes back in line. It never guesses, and it ticks a consent box only if you said Yes to that text.
- **It stops and tells you** at a CAPTCHA, an emailed code, a login or a form error. If it pressed submit and saw no confirmation, it asks you to check instead of trying again.
- **To stop it,** turn it off. A form that hasn't been sent yet stays unsent.

So far it has only been tested on sample forms, so watch the first few real ones.

## Browser extension

The app fills in forms without it. Use it if you want that to happen in your everyday browser, or to save jobs from any page.

1. Open `chrome://extensions` (or `edge://extensions`) and turn on Developer mode.
2. Press Load unpacked and choose the `extension` folder.
3. In Dossier, open Settings and copy the pairing code. Paste it into the extension.

**On the page of a job**, a card comes up by itself. “Apply for me” goes to the form in the same tab and fills it in while you watch: a pointer shows each field, and Stop ends it. You check the form and press submit, unless you turned on sending in the background. “Save job” keeps the job for later. It works on Greenhouse, Lever, Ashby and Workable, and on other sites once you press **Work on other job sites too** in the extension. LinkedIn, Indeed and similar sites are left out, because they forbid it. On the Auto-apply page, “When you open a job page” can also let it start by itself, or turn the card off. If no card comes up, press **Apply for me on this page** in the extension.

**Fill this form** is for applying by hand. It fills empty fields only and never submits, ticks a consent box, fills a password or attaches a file. Questions it can't answer show up in Saved answers. Answer one once and it's filled in next time.

**Open the LinkedIn companion** opens a panel beside the page that rates the jobs you browse there and drafts messages to the people hiring, or sends them if you turn that on. Read [what it does and its risk](companion.md) first.

**Save this job** adds the job you're looking at to your Shortlist. Use it on LinkedIn, Indeed or any other job page.

## Your data

- Everything is in `dossier.db`. If you used the Windows installer, it's in `%LOCALAPPDATA%\Dossier`. Otherwise it's in the `data` folder next to `dossier.py`, which is in `.gitignore`, so it won't end up on GitHub. Settings shows the exact place.
- Moving from a copy you started from its folder to the installed one: save a backup in Settings first, then restore it in the new one.
- The server only answers this computer, and other websites are refused.
- The only things sent out are requests to the job sites and to companies' public pages, a daily download of the company database from GitHub, your GitHub name to GitHub when you ask for your GitHub profile, and your applications when auto-apply is on. Himalayas gets your search words and country, and 4 day week gets your country. The others get no details about you.
- If you connect a mailbox, Dossier also signs in to your email provider to read your inbox. See [replies](replies.md).
- The file isn't encrypted. Use BitLocker or a similar tool if other people use this computer.
- Settings has backup, restore and delete everything.

## AI

Optional, and off until you choose one in Settings. See [the choices](ai.md).
