# The LinkedIn companion

A panel beside the page, opened from the extension's popup. While it is open and turned on, it reads the LinkedIn job, hiring post or profile in front of you,
rates jobs against your profile, keeps the good ones in your Shortlist with the people hiring for them, and drafts a message to one of them. **You send it.**

## LinkedIn's rules

LinkedIn's User Agreement (section 8.2) and its help page on prohibited software don't allow browser extensions that copy from its pages, or anything that
automates activity there. An account can be restricted or closed for it. The companion reads only what is already on your screen and never clicks, scrolls,
types or asks LinkedIn for a page by itself, which makes it far less noticeable than a bot. **It doesn't make it allowed.** So it is off until you tick that you
accept the risk. Changes that would make it navigate, connect or send on LinkedIn are not wanted.

## What it does with a page

| On screen | What happens |
|---|---|
| A job | Read once it has stopped changing: title, company, place, description, the hiring team if the page shows one, and addresses written in the post |
| The feed | Posts on screen that say somebody is hiring. The author is the one to write to |
| A profile | Offers to add that person to the job shown in the panel |

Jobs get Dossier's usual score. At 65 or more (changeable in the panel) a job is kept. With an AI chosen in Settings, jobs that score 35 or more are also
judged by it, and its number is used. Claude Haiku is used with an Anthropic key, whatever model is set for longer writing; other choices use their own model.
It is asked about at most 200 jobs a day. The downloaded model and Chrome's built-in AI aren't used here.

With Claude Haiku 5.5 at $0.10 per million tokens read and $0.50 written, rating 200 jobs should cost about 10 cents. That is an estimate from the size of the
requests, not a measured bill.

## Messages

A plain draft made from your profile appears at once. With an AI, a better one replaces it, unless you have already typed. The AI never gets your contact
details or the reader's name; the greeting and sign-off are added afterwards. A draft that claims something your profile doesn't say is thrown away.

- **Connection note:** up to 200 characters, the limit for a free account.
- **Copy and open their profile:** you press Connect or Message, paste and send.
- **Email:** opens in your own email program. Only an address written in the post is offered. Addresses are never guessed.
- **I sent it:** remembered, so you don't write twice by accident.

## Code

`extension/linkedin.js` reads a page, `extension/companion.js` is the panel, `app/companion.py` rates, keeps and drafts. The routes are `POST /api/ext/companion/`
`see`, `fit`, `keep`, `draft` and `sent`. The people are in the store under `outreach`. AI work goes through the same tasks as the rest ([ai.md](ai.md)).

## Tested, and not tested

`tests/test_companion.py` and `tests/browser/test_companion.js` use made-up pages in `tests/forms/linkedin-*.html`, served at LinkedIn's address by the test.
**It has not been tried on the real LinkedIn**, whose pages may be laid out differently, and no AI company has been called. It looks for English and French headings.
