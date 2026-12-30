# Tailored resumes and job matching: how to use them from other parts

Everything is made from the profile, without a network. Nothing is added. Lines are only reworded when the person asks the AI for it
(`rewrite` in the choices: from the person's own line to the new one, see `docs/ai.md`), and `resume.check_facts`
lists anything in a resume that can't be traced back to the profile.

## How it's tailored

- **Skills in the post's words.** "k8s" in the profile reads "Kubernetes" when the post says that, because a filter looks for the exact word.
  Only names for the same thing are swapped, and `SAME` in `app/skills.py` lists them all. EKS never becomes Kubernetes. When the post has
  the person's own spelling too, it stays. Job titles, summaries and lines are never changed, and a skill's id in `hide` and `show` is the person's own name.
- **What fits comes first**: skills, groups of skills, projects, and lines within a job. Skills from the post count most, then the other words
  a line shares with it, so jobs outside IT are ordered too. Dated jobs keep their order.
- **Nothing that fits is dropped lightly.** No line of a job is left out. Four projects are shown, and up to two more when each adds a skill
  from the post and the PDF doesn't get another page.
- **Tips** name a skill from the post that is only a tag on a project or job. It isn't claimed until the person adds it to their skills.

## The score and the suggestions

`app/polish.py`. The score is Dossier's own estimate from 0 to 100. No employer uses it, and the page says so. Its parts:

| Part | Points | What it looks at |
|---|---|---|
| Skills from the post | 40 | Skills the post names that can be seen on the page. Required ones count three times, one under another name than the post's 0.8, a close one half |
| Headline | 10 | Whether it names the kind of work |
| Numbers | 15 | Lines that say how many, how much or how long. Four in ten is full marks |
| Clear lines | 15 | Lines that start with what the person did, and aren't very short or very long |
| Complete | 15 | Contact details, a link, a summary, dates and lines for every job |
| Length | 5 | Two pages at most |

A part that can't be judged, such as the skills of a post that names none, is left out and the rest counts for more.

Suggestions come from rules (the post's own word for a skill, "Responsible for building" to "Built") and from the AI when the person asks.
They are kept in the table `offers`, and accepted ones become `choices` like any other. A declined one stays away until the person asks for it again.

## From Python

- `app.resume_file(job_id, "pdf" | "docx") -> (name, mime, bytes)`. Job 0 is the general resume. A PDF request returns a Word file
  when the PDF fonts can't show the person's alphabet, so use the name and type it returns.
- `app.approve(job_id, claims_ok, what)` moves a job to Ready to send and keeps a copy of the resume as it was approved.
  From then on that copy is used, whatever changes in the profile.

## From the page (header `X-Dossier: 1`)

- `GET /resume/<job_id>.pdf` and `.docx` download the file. No header needed.
- `GET /api/jobs/<id>/resume` returns `{doc, notes, files: {pdf, docx}, choices, approved, status}`.
- `PUT /api/jobs/<id>/resume` with `{hide: [id], show: [id], headline, summary, rewrite}` replaces the person's choices. `{}` goes back to automatic.
  Changing an approved resume moves the job back to the Shortlist. A sent one can't be changed.
- Its reply also has `score` (`{score, parts: [{name, got, of, say}]}`), `offers` (`{id, kind, about, before, after, why, by}`) and `declined`, a number.
- `POST /api/jobs/<id>/offers` with `{accept: [id], decline: [id], again}` answers suggestions and returns the same reply. `again: true` brings the declined ones back.
- `notes` holds `kept` and `left_out` (`{id, kind, name, why}`), `tips` (strings) and `compare`.
- `GET /api/jobs/<id>` has `match`: `{percent, matched, related, missing}`, each item `{skill, level, via}`.
  `percent` is null when the post names no known skill.

## From the extension

- `POST /api/ext/resume` with `{job_id, format}` returns `{name, mime, data}`, data in base64. Approved jobs only.

## Jobs limited to other countries

`profile.preferences.elsewhere` (true or false, true when missing) is the person's choice to also see and apply to remote jobs
listed for other countries. On: such a job isn't blocked. It loses 15 points and misses the 12 for being open, so the same job
open to everyone always ranks higher. Off: it is blocked and goes to "Not open to you". Jobs in an office abroad are always blocked.
A page that saves the profile has to send the current value back, because a missing one counts as true.

## Scoring again

Saving the profile starts scoring every job again in the background, best jobs first. `GET /api/state` has `rescoring: true` until it's
done. A page should then load its list again. From Python, call `app.rescore()`, not `store.rescore()`.
