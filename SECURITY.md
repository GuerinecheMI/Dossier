# Security

Please report a security problem privately: open the repository's **Security** tab and press **Report a vulnerability**. Don't open a public issue for it. Never include your real profile, database or keys.

Only the latest release gets fixes.

## What Dossier relies on

- The server listens on `127.0.0.1` only. It checks the Host and Origin of every request, wants its own header on every API call, and wants a pairing code from the extension.
- Job posts and web pages are untrusted text. They are shown as text, never as HTML, and instructions inside them must have no effect.
- An AI's reply is untrusted too. It can't press a button that sends, signs in, pays or agrees.
- API keys go only to the company they belong to, and never follow a redirect.
- Programs running under your own user account can read the data folder. Dossier doesn't protect against those.
