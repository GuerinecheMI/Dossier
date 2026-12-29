# Companies

Most companies publish their jobs on a careers page of their own, and many of those run on a few systems, such as Greenhouse, Lever, Ashby, Workable and Teamtailor. Dossier reads those pages directly. Nobody keeps the list of companies by hand: it's a database that updates itself.

```mermaid
flowchart LR
  sites[Job sites] --> tool[Once a day on GitHub: find_companies.py]
  old[Yesterday's database] --> tool
  tool --> file[companies.json, on a GitHub release]
  file -- once a day --> copy[Your copy of Dossier]
  own[Jobs your searches found] --> copy
  copy --> pages[The careers pages that suit you]
```

## How the database is made

Jobs on job sites often link to the company's own careers page. `.github/workflows/companies.yml` runs `tools/find_companies.py` on GitHub every day, without anyone's computer. The tool:

1. reads the public job sites and collects the careers pages their jobs lead to,
2. adds the pages that were already in the database,
3. reads each page to see which remote jobs it has now, politely, as Dossier does everywhere,
4. replaces the file with the new one.

So a company gets in when one of its jobs shows up on a job site. It drops out when its page has been gone for several days, or has had no remote job for four weeks. A page that only fails to answer stays. If a run finds suspiciously few companies, nothing is replaced. To get a company in, there is nothing to edit. If you want its page read whatever the database says, add it yourself under Where to look.

## What the file holds

`companies.json` is attached to a [release with the fixed tag `companies`](https://github.com/GuerinecheMI/Dossier/releases/tag/companies). It isn't in the repository, which holds source code only, and that release is not a version of Dossier.

```json
{"version": 1, "made_at": "2026-12-29T03:00:00Z", "companies": [
  {"name": "Acme", "url": "https://jobs.lever.co/acme", "jobs": 12, "places": ["Remote, EMEA", "Worldwide"]}
]}
```

| Field | Meaning |
|---|---|
| `name`, `url` | The company and its careers page |
| `jobs` | How many remote jobs the page had |
| `places` | Up to 12 different places those jobs named, in the page's own words |

It has no job posts and nothing about any person.

## What your copy does with it

- **It pulls the file once a day** while it's running. The app and the full extension do the same. It's a plain download, and nothing about you is sent.
- **It picks the pages that suit you.** Reading every page would take too long, so it compares `places` with where you live and work, and reads at most about 200 pages in a search. The choice is made on your computer.
- **It learns more by itself.** Jobs from your own searches lead to careers pages too, and those are added to your copy. They stay on your computer and are never sent to the database.

## Without GitHub

If GitHub can't be reached, or the file is broken, the last good copy keeps working. If there's no copy yet, Dossier still searches the job sites and the pages it learned itself.

## Run it by hand

```
python tools/find_companies.py companies.json
```

It needs only Python and stops after 45 minutes, or sooner with `--minutes`. It reads many real sites, so it shouldn't be run over and over. On GitHub, open **Actions**, choose the companies workflow and press **Run workflow**.

GitHub stops a schedule in a public repository after 60 days without activity there. The last database stays available and copies keep using it, but it gets old. To start it again, open the workflow under **Actions** and press **Enable workflow**.

The rules for recognising a careers page are in `pages_in` in `app/companies.py`. The tool and the program share them, so a fix there helps both.

## What we know, and what we don't

Before this, Dossier had a list of 135 pages kept by hand. In December 2026 we took the 7,575 jobs that one real copy had collected, looked at where the other job sites led, and read both sets of pages with the same filter:

| | List kept by hand | Found in jobs |
|---|---|---|
| Careers pages | 135 | 333 |
| Jobs | 4,186 | 9,419 |
| Open to someone in Algeria | 520 | 624 |
| Time to read them all | 44 seconds | 295 seconds |

Of the open jobs, 384 were in both. The pages found in jobs had 240 that the list missed, and missed 136 that the list had.

That's why the first database starts from the pages of the old list, checked like any other. With both sets in the database, 433 pages, one search on 29 December 2026 picked 200 of them for the same person. It took 67 seconds and found 683 open jobs, against 520 and 44 seconds with the old list.

- **Known:** jobs from other sites lead to more careers pages than the list had, and to somewhat more jobs that are open to this person. Reading them takes much longer, which is why your copy picks.
- **Not known:** how this works out for other countries and other kinds of work, because it was measured once, with one person's jobs. How the database grows over weeks hasn't been measured either.
