# Changelog

## 0.4 beta, 31 December 2026

- Open a job in your browser, and the extension offers to apply for you there. It sees the Apply button or the form, goes to the form in the same tab and fills it in while you watch: a pointer shows each field, and Stop ends it. The same card saves the job in one click.
- Auto-apply, Settings has “When you open a job page”: offer to apply, start by itself, or off. Starting by itself works on Greenhouse, Lever, Ashby and Workable.
- The fields that still need you are marked in the form itself, each with a tag beside it, until you fill them in. “Show me” takes you to the next one.
- On a form you check, Dossier makes at most three guesses, and a panel over the form shows each question and answer in full. Say it looks right, or change it.
- The first form you start from Dossier is filled in where you can see it, too.
- A LinkedIn companion in the extension: a side panel that rates the jobs on your screen, keeps the good ones with the people hiring for them, and drafts a connection note, message or email that you send yourself, or that goes by itself if you turn that on, within daily limits. Job openings announced in ordinary feed posts are pointed out, and the employer's own website is looked at for an address. LinkedIn doesn't allow extensions that read its pages, so it is off until you accept that. It hasn't been tried on the real LinkedIn yet.
- Each job in the list shows what the work is, the pay when the post names it, and the skills you share with it, instead of only a title and a score.
- A job opens on a short Summary: the pay, what you'd do, what they ask for, and one line on how well it fits you. Why it got its score is one press further, and the post has a tab of its own beside it. Whichever of the two you used last stays open from job to job.
- When no AI is set up, Today, Auto-apply, the letter and the list before sending say so and what that means. Setting one up takes one box, and Dossier offers it once before the first application. Everything still works without one.
- Nothing is sent before your profile has a name, email, phone, city, country, skills and a job, project or school. Dossier asks for what's missing in one box, along with the questions nearly every form asks.
- The headline, summary and introduction in your profile are written for you in the first run, from what your profile already says. An AI can write them if you have one. You can change them at any time.
- The Resume tab scores the resume for the job, says what each part of the score looked at, and suggests better wording. Every suggestion shows the line before and after, and nothing changes until you press Use it. “Tailor with AI” now makes suggestions too, where it used to change the lines at once.
- Replies: connect your mailbox, and answers to the applications you sent are listed in one place, with what they say: an interview, a no, a test, an offer. Dossier only reads, keeps nothing else, and moves a job only when you press the button. Not for Outlook and Hotmail, which don't allow it, and not in the full extension.
- Jobs show their pay by the hour, and remote jobs show how many hours of your day you share with the team.
- An Interview tab for each job: likely questions with what you can say from your own profile, room for your notes, and questions to ask them. It works without AI, and an AI can add questions about that very job.
- Dossier as a skill for Claude: it finds and scores jobs, tailors resumes and letters, and fills in forms in a browser that Claude can use, with the same job search and fact checks as the app. See [docs/skill.md](docs/skill.md).

## 0.3 beta, 29 December 2026

- Dossier finds companies by itself. A database of careers pages updates itself on GitHub every day, your copy downloads it once a day and reads the pages that suit you, and it learns more from your own searches. The list of companies kept by hand is gone.
- Resumes, letters and answers use the job post's own words for what you have really done: "JS" becomes "JavaScript" when the post says so, and more of your matching work is shown. The checks no longer refuse such honest wording, and catch more made-up claims, such as years of experience your dates don't show.
- Forms that ask for your education and past jobs are filled in from your profile, also when a form repeats them. A day that your profile doesn't have is never made up.
- Your profile can hold your street, postal code and state, for forms that ask. They aren't on your resume.
- More forms can be read: those built from closed-off components, such as SmartRecruiters', lists that a library draws in its own way, dropdowns with a search box, dates in several boxes, and forms in a frame of the same site.
- In "I check and submit", the next step of a form is filled in when you get there.
- Tried on real application forms, without sending any. Dropdowns that Dossier filled in are no longer listed as missing, the city is chosen on Lever and Ashby too, and long lists of schools are searched.
- Forms are ready sooner: about 15 seconds instead of 35 on Greenhouse, and 10 instead of 70 on some Lever pages.
- More wordings of the questions about work permits, age, languages, your last university and where you live are understood. Questions that only look like one of these, such as "Have you ever been denied the right to work?", are left to you.
- A link to your GitHub no longer lands in a question that only mentions GitHub.
- When Dossier picks jobs by itself, it waits 15 days before it applies to the same company again. You can change that in Auto-apply.
- Dossier notices when a site says you already applied, and lets no AI write unseen where the employer asks for that.
- The app works on its own: it opens a browser window of its own, fills in and sends applications there, and needs no extension. It uses the Chrome or Edge that is already installed.
- On Windows, opening Dossier while it was slow to answer could start a second copy beside the first, on the same data. Now it always opens the one that runs.
- One normal installer for Windows, `Dossier-Setup.exe`. Python comes with it. It replaces the `.bat` files, and Dossier is removed like any other program, under Installed apps.
- `python dossier.py --stop` and `--replace`. The options `--install` and `--uninstall` are gone.
- Settings has “Where forms open”: Dossier's own window, or your browser with the extension.
- The full extension: Dossier in one install, with no program beside it. It uses the same code, and a backup from the program can be restored in it.

## 0.2 beta, 28 December 2026

The first public release.

- Finds jobs on about 20 job sites and the careers pages of more than 130 companies, scores them and says why.
- Makes a letter and a PDF or Word resume for each job, from the profile only.
- A browser extension that fills in Greenhouse, Lever, Ashby, Workable and many other forms, for you to check, or sends them in the background.
- Makes a profile from GitHub, LinkedIn's PDF or an old resume.
- Optional AI, off by default: Chrome's built-in AI, a model the extension downloads, Ollama, your own Cloudflare relay, or your own OpenAI or Anthropic key.
