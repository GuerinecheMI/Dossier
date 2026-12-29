# Finding and filling forms

## From a listing to its form

1. `apply.apply_url`: the address is already a form on Greenhouse, Lever, Ashby or Workable.
2. `finder.py`: the company, by name, on those four. Whole companies at a time.
3. `trail.py`: one listing at a time, for what is left. The listing's Apply link, or the company's site from the listing's own data, its careers page and the
   careers system it uses (12 kinds, plus Workday through the list it publishes for search engines), or the company's name on more careers systems.
4. The person's browser: the listing opens there. The person signs in or presses Apply, and `arrived()` in `background.js` fills in the form when it opens, also in a new tab.

`trail.look` runs after `finder.look`, 200 jobs at a time. The address goes into `jobs.form`, the outcome into the table `trails` (`why`: how it was found, or gone, absent, email, blocked, many, lost).

Rules it keeps:
- `robots.txt` with `*` and `$`, which Python's own reader ignores. A link that robots.txt closes is kept as an address for the person's browser, and never read.
- https on the open web only: no ports, no IP addresses, no private networks, also after a redirect.
- A page found by the company's name alone counts only when the job's text agrees (`_backed`), because other companies can have the same name.
- The extension doesn't press an Apply button that has a robot check behind it. The person does.

SmartRecruiters is left out: its robots.txt closes its list to programs. That costs large employers such as Sopra Steria and Nagarro.

This is about the form for a job Dossier already has. Which careers pages it reads to find jobs is in [companies.md](companies.md). A form found here can also teach it a new careers page.

## What `form.js` can read

- Open shadow roots, through `all`, `up`, `closest` and `get`. Use those and not `querySelectorAll`, `parentElement` or `closest` on anything that may be in a component. Closed roots can't be read.
- A native list hidden by select2, Chosen, Choices, Nice Select, Selectize, Tom Select or Bootstrap Select is filled in itself, because it is what gets sent.
- `tests/forms/components.html` has all of these. The real SmartRecruiters and Workday pages have not been tried.

## Measuring

- Finding: copy the jobs without anything personal, take a random sample, call `trail.follow` on each. Keep the sample you tune on apart from the one you report.
- Filling: `tests/browser/measure_forms.js`. `save` opens real forms, only reads them and keeps a copy. `fill` fills in the copies with the real extension and server, a made-up person and no network.
  A copy can't answer lookups, so places that are searched while typing and uploads can't be judged there.

## Results of 28 December 2026

| Measure | Before `trail.py` | With it |
|---|---|---|
| Listings with a form found without the person, sample 1 (300 random jobs, looked at while tuning) | 166 (55%) | 247 (82%) |
| The same, sample 2 (300 other jobs) | 154 (51%) | 243 (81%) |
| Addresses that opened a live form, out of 60 | | 59 |
| Name, contact and resume fields filled in, on copies of 56 real forms | | 237 of 238 |
| All required fields filled in, the same forms, no AI | | 283 of 583 (49%) |

The goal is 95%. Most of what's missing is behind a free account, a robot check or a robots.txt that says no. There the listing opens in the person's browser, which has been tried on a made-up site only.

What stays empty: consent, demographics, opinions, experience questions, and places searched while typing, which a saved copy can't answer.
