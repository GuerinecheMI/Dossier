# Changelog

## Not released yet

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
