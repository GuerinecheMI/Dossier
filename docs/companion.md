# The LinkedIn companion

A panel beside the page, opened from the extension's popup. While it is open and turned on, it reads the LinkedIn job, hiring post or profile in front of you,
rates jobs against your profile, keeps the good ones in your Shortlist with the people hiring for them, and drafts a message to one of them.
**You send it, unless you turn on [sending by itself](#sending-by-itself).**

## LinkedIn's rules

LinkedIn's User Agreement (section 8.2) and its help page on prohibited software don't allow browser extensions that copy from its pages, or anything that
automates activity there. An account can be restricted or closed for it. Reading only what is already on your screen is far less noticeable than a bot.
**It doesn't make it allowed.** So the companion is off until you tick that you accept the risk. Sending on LinkedIn by itself is the kind of automation
LinkedIn looks for, and carries much more of that risk. It is a second switch, off until you turn it on.

## What it does with a page

| On screen | What happens |
|---|---|
| A job | Read once it has stopped changing: title, company, place, description, the hiring team if the page shows one, and addresses written in the post |
| The feed | Posts on screen that offer work, said outright or in ordinary words ("my team is looking for a ... engineer"). People looking for work are skipped |
| A company's About page | If it is the employer of the job shown, its website is looked at for an address |
| A profile | Offers to add that person to the job shown in the panel |

The panel shows one page at a time: the jobs you've seen, then one job, the people hiring for it, and a message to one of them. The settings are behind
a button of their own. A job you open on LinkedIn comes up by itself, except while you're writing a message.

Jobs get Dossier's usual score, in green, yellow, blue or grey from a strong match to a weak one. At 65 or more (changeable in the settings) a job is kept. With an AI chosen in Settings, jobs that score 35 or more are also
judged by it, and its number is used. Claude Haiku is used with an Anthropic key, whatever model is set for longer writing; other choices use their own model.
It is asked about at most 200 jobs a day. The downloaded model and Chrome's built-in AI aren't used here.

With Claude Haiku 5.5 at $0.10 per million tokens read and $0.50 written, rating 200 jobs should cost about 10 cents. That is an estimate from the size of the
requests, not a measured bill.

## Openings in the feed

For a post worth applying to, the panel and a notification say so, and **Go to it** opens what the post links to, or the post. With an AI chosen, it can also
say a post is no opening after all, and then nothing is kept or sent. Filling in and sending the application is not part of the companion.

**The employer's address.** If the post has none, Dossier looks on the employer's own website: the page the post links to, or the website on their LinkedIn
About page once you open it (**Find their email** takes you there). It reads at most four pages, follows robots.txt, and only takes addresses on that
website's own domain. An address for applicants (careers@, jobs@, hr@ and the like) can be sent to by itself; a general one (contact@, info@) is only ever
written to by you. Addresses are never guessed, and short links and job systems aren't read.

## Messages

A plain draft made from your profile appears at once. With an AI, a better one replaces it, unless you have already typed. The AI never gets your contact
details or the reader's name; the greeting and sign-off are added afterwards. A draft that claims something your profile doesn't say is thrown away.

- **Connection note:** up to 200 characters, the limit for a free account.
- **Copy and open their profile:** you press Connect or Message, paste and send.
- **Email:** opens in your own email program. Only an address written in the post or on the employer's website is offered.
- **I sent it:** remembered, so you don't write twice by accident.

## Sending by itself

Two switches in the panel's settings, one for LinkedIn and one for email, both off. With one on, a job that the companion keeps gets one message to one person,
without you reading it first. The panel counts down 20 seconds, in which you can stop it.

| Rule | |
|---|---|
| Who | The first person in the hiring team, or the author of the post. Else the first address in the post, or an applicants' address from the employer's website |
| How often | One message for each job, and never the same person or address twice |
| Limits | LinkedIn: 10 a day, 2 minutes apart. Email: 20 a day, 30 seconds apart |
| Wording | The AI's draft when it passes the checks, else the plain draft |
| Anything unexpected | It stops and leaves the profile open. It isn't tried again by itself. If LinkedIn shows a warning or a limit, its switch turns off |

**LinkedIn:** the profile opens in a tab behind yours. If you aren't connected, it sends a connection request with the note; if you are, a message.
The panel has to stay open. Free accounts get only a few notes a month; when LinkedIn offers no place for one, nothing is sent.

**Email** needs the Dossier app, not the full extension, which can't open a mail connection. Give the panel your address and an app password
(for Gmail, made in your Google account under Security). Dossier signs in once to check it, and attaches your resume for the job. The password stays in
Dossier's data and is never part of a backup. A restored backup never turns sending on.

## Code

`extension/linkedin.js` reads a page, `extension/companion.js` is the panel, `app/companion.py` rates, keeps and drafts. The routes are `POST /api/ext/companion/`
`see`, `fit`, `keep`, `draft`, `sent`, `options`, `mail`, `claim`, `report`, `email` and `employer`. `extension/linkedin_send.js` sends on LinkedIn. The people are in the store under `outreach`. AI work goes through the same tasks as the rest ([ai.md](ai.md)).

## Tested, and not tested

`tests/test_companion.py` and `tests/browser/test_companion.js` use made-up pages in `tests/forms/linkedin-*.html`, served at LinkedIn's address by the test.
**It has not been tried on the real LinkedIn**, whose pages and buttons may be laid out differently, and no AI company or real mailbox has been used.
Expect sending on LinkedIn to need fixes. Watch the first few. It looks for English and French headings.
