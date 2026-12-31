# Making the profile

The profile is `dossier-data/profile.json`. Work from what the person already has, in this order:

1. **They use Dossier already.** In the app or extension: Settings, then the backup. `dossier restore backup.json` brings over the profile, saved answers and earlier applications.
2. **An old CV, or LinkedIn's PDF** (on their LinkedIn profile: More or Resources, then Save to PDF). Read the file yourself. Don't open their LinkedIn pages in the browser: LinkedIn restricts accounts for automation.
3. **GitHub.** Their public page and repositories show projects and what they are built with. A repository they forked or never touched isn't their work, so ask.
4. **Nothing.** Ask what they have done lately, in their own words, and write it up.

Then show them the profile as a short readable summary, not as JSON, and ask them to correct it. Only after that ask for what's missing.

## The file

Every field is optional, but leave out what you don't know. Don't write "N/A".

```json
{
  "first_name": "Lina", "last_name": "Benali", "full_name": "Lina Benali",
  "email": "lina@example.com", "phone": "+213 000 00 00 00",
  "street": "", "postcode": "", "city": "Algiers", "region": "", "country": "Algeria",
  "linkedin": "", "github": "https://example.com/lina", "website": "",
  "headline": "Telecom engineering student, networks and embedded systems",
  "intro": "I'm a fourth-year telecom engineering student in Algiers",
  "summary": "Two or three sentences for the top of a general resume.",
  "availability": "I can work 20 hours a week during the semester",
  "years_experience": 1,
  "skills": ["Python", "Linux", "VLAN"],
  "experience": [{"title": "Network intern", "place": "Noorlane Relay, Algiers", "dates": "Jul 2026 to Sep 2026",
                  "bullets": ["Wrote a Python script that saves switch configurations every night"], "skills": ["Python"]}],
  "projects": [{"name": "Lab network monitor", "summary": "A Python service that checks 24 switches", "link": "", "skills": ["Python"]}],
  "education": [{"title": "Engineering degree in telecommunications", "place": "Sample Institute", "dates": "2023 to 2028", "notes": ""}],
  "languages": [{"name": "French", "level": "Fluent"}],
  "facts": {"work_in": ["Algeria"], "pay": "", "start": "", "adult": ""},
  "preferences": {"titles": ["Network Engineer"], "keywords": ["networking"], "searches": ["network engineer"],
                  "job_types": ["Part-time"], "regions": ["Africa", "EMEA"], "exclude": ["commission only"], "elsewhere": true},
  "limits": {"per_day": 10, "company_days": 15}
}
```

- **bullets** and **summary** of a project carry the application. Ask for the detail that makes them concrete: how many, with what, for whom, what came of it. Write down only what the person tells you.
- **skills** holds what they would be happy to be asked about in an interview.
- **facts** are the questions nearly every form repeats. `work_in` lists the countries where they may work without a visa. Only the person can answer these.
- **preferences.titles** decides most of the score. Suggest three to six titles that employers really use for their kind of work. `regions` are regions a job may be limited to that include them, such as EMEA. `elsewhere` is false if they don't want remote jobs meant for other countries. `exclude` hides jobs with those words.
- **limits**: applications in 24 hours, and days before applying to the same company again.

## Saved answers

`answers.json` is a list of `{"question": "...", "answer": "..."}`. When the person answers a question that other forms will ask too, add it with the question in its exact words. An answer about one company ("Why us?") isn't one of those.
