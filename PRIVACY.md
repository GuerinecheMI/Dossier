# Privacy

Dossier runs on your computer. The project has no server, no accounts and no analytics, and nobody but you can see your data.

## What is kept, and where

- **Your profile, resumes, jobs, letters and answers:** in the file `data/dossier.db`, inside the Dossier folder. It isn't encrypted, so use disk encryption if other people use your computer. With the full extension, it's in the extension's own storage in your browser profile, and removing the extension deletes it.
- **API keys and the relay's access code:** in the same place. They are never shown again, never written to a log and never part of a backup.
- **Your mailbox, if you connect one:** the address and the app password, in the same place and under the same rules as API keys. Of your emails, Dossier keeps only those that answer an application you sent: sender, subject, date and text. These are part of a backup. “Stop reading my mailbox” forgets the address and the app password.
- **Dossier's own browser window:** cookies, sign-ins and history of the job sites opened there, in `data/browser`. It's apart from your everyday browser, and “Delete everything” removes it.
- **A downloaded model:** in the storage of Dossier's own window or of the extension. Removing it in Settings, or removing the extension, deletes it.
- **Companies it learned from your searches:** their names and careers pages, on your computer with the rest of your data. They are never sent to the shared company database.

Settings has a backup, and a button that deletes everything.

- **People hiring for jobs you kept:** if you use the LinkedIn companion, their name, role, profile address or email address as shown on the page, and when you wrote to them. They are kept with your jobs, are part of a backup, and “Delete everything” removes them. If you set up email sending, your mailbox address and app password are kept too, never in a backup.

## What leaves your computer

| What | To whom | When |
|---|---|---|
| Requests for job lists. Himalayas also gets your search words and country, and 4 day week your country | The job sites listed in Where to look, and companies' careers pages | Every 12 hours, or when you press Find new jobs |
| A download of the [company database](docs/companies.md), a public file. Nothing about you is sent, but like any website, GitHub sees your IP address | GitHub | Once a day |
| Requests for public pages and logos | Companies whose jobs you have | While looking for application forms and logos |
| Your GitHub name | GitHub | When you import from GitHub |
| Your application: name, contact details, resume, letter and answers | The employer's application form | When you submit it, or when auto-apply does after you turned it on |
| The message, your name and your resume | The person you write to, through your own email provider or LinkedIn | Only when you turned on sending by itself |
| Requests for up to four public pages | An employer's own website, named in a post or on their LinkedIn page | With the companion on, to find an address for applicants |
| A LinkedIn job post on your screen and your profile without name, email, phone and links, never the names of the people hiring | The AI you chose | Only with the companion turned on and an AI chosen |
| The job post, the question and your profile without name, email, phone and links | The AI company, or your own Cloudflare account | Only if you chose an online AI |
| Your address, your app password and requests to read your inbox, over an encrypted connection | Your own email provider | Only if you connect a mailbox: every half hour, and when you press Look now |
| A request for the model file | Hugging Face | Only when you press Download |

AI that runs on your computer (Chrome's, the downloaded model, Ollama) sends nothing out.

## The Claude skill

With the [skill](docs/skill.md), Claude does the work, so your profile, the job posts, your answers and what is on the forms go to Anthropic as part of your conversation, under your Claude account's settings. Unlike with the other AI choices, that includes your name, email and phone, because Claude types them into the forms. The skill's own program sends nothing about you except what the table says about job lists.

## Dossier's own window

It is the Chrome or Edge on your computer, so that browser's own maker may receive what it always does, such as update checks. Dossier turns its sync off.

## The browser extension

It reads and fills in pages on the supported application sites. With the LinkedIn companion turned on, it also reads the LinkedIn page in front while the side panel is open. It works on other sites only if you allow that in its popup. On those sites it checks each page you open for a job with an Apply button or a form. What it finds goes only to Dossier on your computer, for the match, and is kept only when you press Apply for me or Save job, or when you let it start by itself. You can turn this off on the Auto-apply page. It talks to Dossier at `127.0.0.1:8765` with a pairing code, and to no server of ours. The full extension has the program inside, so it doesn't talk to `127.0.0.1` for that. It reads the job sites itself, without your cookies for them.
