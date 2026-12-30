# Replies from employers

`app/replies.py` reads answers to applications from the person's own mailbox and lists them on the Replies page. It's off until they connect one.
There is no server of ours in between: Dossier signs in to their email provider itself, over IMAP.

## What it does and doesn't do

- It opens the inbox read-only (`EXAMINE`) and asks for text with `PEEK`, so nothing is marked as read. It can't answer, move or delete an email.
- It looks every half hour, and when the person presses **Look now**. The first time it looks 60 days back, later 14.
- It reads the sender and subject of each recent email, and the text only of those that could be about an application. What isn't about one is dropped at once.
- No AI sees an email. Plain rules decide what it says.
- A job never moves by itself. The page offers the move, with Undo.
- When the provider refuses the password, it stops trying until the person connects again.

## Which mailboxes work

Gmail, Yahoo, iCloud and most others, with an **app password**: a password the provider makes for one program. Gmail needs
[2-Step Verification](https://support.google.com/accounts/answer/185833) for it. Servers of well-known providers are in `SERVERS`, for others the person types the name.

Outlook, Hotmail and Live don't: Microsoft stopped accepting passwords from programs. Forwarding those emails to a mailbox that works is a way around it.
The full extension can't open a mail connection, and the practice copy never does.

## Which application an email is about

`fits` compares the sender and subject with the jobs in Applied, Interview, Offer and Rejected. An email counts when it names the company and comes from a hiring system
(`SYSTEMS`), from the company's own address, or speaks of an application. When that isn't clear, the text has to name the company and speak of an application (`STRONG`).
An email from before the application never counts. With two jobs at one company, the title decides, then the newest application.

`kind_of` gives one of `interview`, `offer`, `rejected`, `task`, `received` and `other`. Sentences that only say what may happen ("If your profile fits, we'll invite you") don't count.
It can be wrong, so the menu next to each email changes what it says, and **Not about this job** takes it out for good.

## Routes (header `X-Dossier: 1`)

| Route | What it does |
|---|---|
| `GET /api/replies` | `{possible, user, host, at, error, looking, unread, sent, replies: [{id, at, sender, address, subject, body, kind, says, to, gmail, seen, job}]}`. `to` is the folder it points to, or `""`. The password is never returned |
| `POST /api/replies/mailbox` `{user, password, host, port}` | Signs in once, and keeps the mailbox only if that worked. An empty `user` forgets it |
| `POST /api/replies/look` | Looks now, in the background |
| `POST /api/replies/seen` | Marks all as read in Dossier, not in the mailbox |
| `POST /api/replies/<id>` `{kind}` or `{hidden: true}` | Corrects one, or takes it out |

The mailbox is in the store under `mailbox`, which is private: it's never in a backup. The replies are.

## Tested

`tests/test_replies.py` talks to a pretend mail server on this computer. It hasn't been tried on a real mailbox yet.
