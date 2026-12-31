# The Claude skill

A [skill](https://claude.com/docs/skills/how-to) is a folder of instructions and scripts that Claude uses when a task calls for it. This one lets Claude run a job search with Dossier's own parts. Claude reads, writes and works in the browser. Dossier's program does what has to be exact: it reads the job sites, scores jobs, makes the resume files, checks every text against the profile, and keeps the list of what was sent.

It doesn't replace the app or the extension, which work without any AI and without an account.

## Install it

1. Get `dossier-skill-….zip` from the [releases](https://github.com/GuerinecheMI/Dossier/releases), or run `python tools/build_skill.py` and take it from `dist/`. Don't unpack it.
2. In Claude, open Settings, then Capabilities, and turn on code execution and file creation.
3. Open [Plugins](https://claude.ai/plugins), or Customize, then Skills, in older versions. Press Add and upload the ZIP.
4. Turn the skill on, and say what you want: “Find me jobs that fit my CV”, with the CV attached.

If you already use Dossier, give Claude a backup from Dossier's Settings. It takes over your profile, answers and earlier applications.

In Claude Code, unpack the ZIP into `~/.claude/skills/` instead.

## What works where

| Where | Jobs, resumes, letters | Filling in forms |
|---|---|---|
| Chat on claude.ai or in the app, also on the free plan | Yes. If Claude's computer can't reach the job sites, it searches the web instead. Keep the files it gives you in a Claude project, because the next chat starts empty | No |
| Cowork, with [Claude in Chrome](https://claude.com/chrome) | Yes. With a folder of yours connected, everything stays there | Yes. Needs a paid Claude plan and Google Chrome |
| Claude Code, with Claude in Chrome | Yes | Yes, with the same needs |

Plans and names change, so Claude's own pages are the ones to trust. This was looked up on 31 December 2026.

- Claude asks before it enters personal details on a site, and may ask again before it sends a form. That is Claude's own safety, and the skill can't switch it off.
- If Chrome refuses to attach the resume, open `chrome://extensions`, then Details of the Claude extension, and allow access to file URLs. Otherwise Claude gives you the file to drop on the form.
- It costs nothing beyond your Claude plan, but long forms use up its limits.

## Tested, and not tested

On 31 December 2026, on three live application forms (Greenhouse, Lever and Ashby) with an invented person and everything that sends blocked:

| | Required fields filled in |
|---|---|
| Dossier's rules alone | 24 of 33 |
| Claude, following the skill | 29 of 33 |

The other four were a visa status, a past employer's contract, links to open source work and a story about the person's own work. The invented profile didn't hold them, so the skill has Claude ask. Three forms are too few for a promise, and one Claude did both the filling and the counting.

The forms were filled in with an automated Chromium, not with Claude in Chrome. Not tried yet: the skill in a real Claude account, attaching a resume through Claude in Chrome, and a real application.

## How it's made

| Part | What it is |
|---|---|
| `skill/SKILL.md` | The steps, and what Claude has to ask first |
| `skill/references/` | How to make a profile, and how to fill in a form |
| `skill/scripts/dossier.py` | The commands. It keeps plain files in one folder and never sends anything |
| `tools/build_skill.py` | Puts these together with the modules of `app/` that the script uses, and writes `references/writing.md` from the guidelines in `app/writer.py` |

So a change to a job site, the scoring or the guidelines reaches the skill with the next build. `tests/test_skill.py` runs the commands and checks the ZIP. To try the script from the repository, run `python skill/scripts/dossier.py --help`.
