# Your own AI relay

A small program for [Cloudflare Workers](https://developers.cloudflare.com/workers/) that lets Dossier use an AI on your own Cloudflare account. It's optional. Use it if your computer is too small to run a model and you don't want to pay for a key.

- **It's free within limits.** Cloudflare's free plan includes [10,000 units ("neurons") of AI a day](https://developers.cloudflare.com/workers-ai/platform/pricing/). We estimate that this is enough for 40 to 60 written texts a day. On the free plan, Cloudflare answers with an error when it's used up and doesn't charge you. Dossier tells you, and it works again after 00:00 UTC.
- **It's only for you.** Nobody runs a shared relay for Dossier. Yours answers only to your access code, and stays closed until you set one.
- **It keeps nothing.** The relay has no storage, and its logs are off. Cloudflare's own terms apply to the AI.

Dossier sends it the writing task: the job post, the question, and your profile without your name, email, phone and links.

## Set it up

You need a free [Cloudflare account](https://dash.cloudflare.com/sign-up) and [Node.js](https://nodejs.org) 22 or newer.

1. In a terminal, from this folder:

   ```
   npm install
   npx wrangler login
   npx wrangler deploy
   ```

   At the end it shows the address, such as `https://dossier-relay.your-name.workers.dev`.

2. Make a code of 16 characters or more. This prints a good one:

   ```
   node -e "console.log(require('crypto').randomBytes(24).toString('base64url'))"
   ```

3. Give it to the relay. Paste the code when it asks:

   ```
   npx wrangler secret put ACCESS_CODE
   ```

4. In Dossier, open Settings, choose **My own Cloudflare relay**, enter the address and the code, and press **Try it**.

Everything the relay writes is shown to you before it's sent anywhere.

## Change the model

The default is `@cf/meta/llama-3.3-70b-instruct-fp8-fast`. To use another one that supports [JSON mode](https://developers.cloudflare.com/workers-ai/features/json-mode/), add this to `wrangler.jsonc` and deploy again:

```
"vars": { "MODEL": "@cf/..." }
```

## Try it on your computer

Copy `.dev.vars.example` to `.dev.vars`, put a code in it and run `npx wrangler dev`. The AI itself still runs at Cloudflare and counts towards your allowance. In Dossier, use the address `http://127.0.0.1:8787`.

`npm test` runs the tests with a stand-in for the AI, without an account.

## Remove it

`npx wrangler delete`, then choose something else in Dossier's Settings.
