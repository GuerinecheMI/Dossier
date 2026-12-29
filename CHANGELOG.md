# Changelog

## Not released yet

- Dossier finds companies by itself. A database of careers pages updates itself on GitHub every day, your copy downloads it once a day and reads the pages that suit you, and it learns more from your own searches. The list of companies kept by hand is gone.
- Resumes, letters and answers use the job post's own words for what you have really done: "JS" becomes "JavaScript" when the post says so, and more of your matching work is shown. The checks no longer refuse such honest wording, and catch more made-up claims, such as years of experience your dates don't show.
- Forms that ask for your education and past jobs are filled in from your profile, also when a form repeats them. A day that your profile doesn't have is never made up.
- Your profile can hold your street, postal code and state, for forms that ask. They aren't on your resume.
- More forms can be read: those built from closed-off components, such as SmartRecruiters', lists that a library draws in its own way, dropdowns with a search box, dates in several boxes, and forms in a frame of the same site.
- In "I check and submit", the next step of a form is filled in when you get there.
- When Dossier picks jobs by itself, it waits 15 days before it applies to the same company again. You can change that in Auto-apply.
- Dossier notices when a site says you already applied, and lets no AI write unseen where the employer asks for that.
- The app works on its own: it opens a browser window of its own, fills in and sends applications there, and needs no extension. It uses the Chrome or Edge that is already installed.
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
