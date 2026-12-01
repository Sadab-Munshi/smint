# ✨ Smint — subdomain link-in-bio pages

Every user gets their own real subdomain — `john.sm.int.yt` — plus an AI that
designs the page from a one-sentence description. Changes save as you type.

**Stack:** Python 3 standard library (HTTP server) + SQLite + vanilla JS.
No pip installs, no frontend build, no framework.

---

## How it works

```
john.sm.int.yt        →  public page for slug "john"
*.sm.int.yt           →  wildcard custom domain on Render (one TLS cert)
sm.int.yt             →  landing page + sign-in
sm.int.yt/app         →  dashboard / editor
```

Routing is by **Host header**: the app strips the `BASE_DOMAIN` suffix to get a
slug and renders that page on the server. Unknown names get a "claim this name"
page instead of a generic 404.

Locally, `BASE_DOMAIN=localhost` disables subdomain routing and pages are served
from `/p/<slug>` so you can develop without DNS.

---

## Quick start

```bash
./run.sh                                   # http://localhost:8000
```

All three integrations are optional:

| Env var | Without it |
|---|---|
| `GEMINI_API_KEY` | AI runs in **demo mode** — prompt-aware sample pages, clearly labelled |
| `RESEND_API_KEY` | Magic-link URLs print to the server log and are returned to the browser |
| `BASE_DOMAIN` | Defaults to `localhost`, pages at `/p/<slug>` |

Full variable list:

| Variable | Default | Purpose |
|---|---|---|
| `PORT` | `8000` | Listen port (Render sets this) |
| `HOST` | `0.0.0.0` | Bind address |
| `BASE_DOMAIN` | `localhost` | Apex for user subdomains |
| `PATH_MODE` | off | `1` = serve pages at `/p/<slug>` (for hosts without wildcard domains) |
| `PUBLIC_ORIGIN` | — | Explicit origin used in links/emails, e.g. `https://sm.int.yt` |
| `DB_PATH` | `./data/smint.db` | SQLite file — point at a mounted disk |
| `GEMINI_API_KEY` | — | Enables real AI generation |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Any model with structured output |
| `RESEND_API_KEY` | — | Sends magic-link emails |
| `.env` file | — | Local dev only — loaded at startup, gitignored, ignored by hosts |
| `MAIL_FROM` | `Smint <login@sm.int.yt>` | Sender address |
| `AI_PER_USER_DAILY` | `15` | Per-user AI builds per 24h |
| `AI_GLOBAL_HOURLY` | `40` | Site-wide AI builds per hour |

---

## Hosting options

| Host | Free tier viable? | Notes |
|---|---|---|
| **Voroa** (Mumbai) | ✅ **Yes** | Free tier includes a persistent disk and no cold starts. Deploy with the **Docker runtime** — Voroa misdetects this repo as Node. See **[voroa.md](voroa.md)**. |
| **Render** | ❌ No (needs Starter) | Deploy as a **Docker web service** — Render auto-detects the Dockerfile. Free plan cannot attach a disk, so use Starter. Checklist: [docs/render-checklist.md](docs/render-checklist.md). |
| **Cloudflare** | ❌ No (for hosting) | Workers run Pyodide (no threads/disk); see [docs/hosting-and-domains.md](docs/hosting-and-domains.md). Cloudflare is still a great DNS layer. |

Two URL shapes are supported with no code change:

```
subdomain mode   john.sm.int.yt    ← needs a wildcard custom domain + cert
path mode        sm.int.yt/p/john  ← needs only a normal custom domain
```

Set `PATH_MODE=1` for the second. Everything else (AI build, editor, themes,
click tracking, email capture) behaves identically.

## Deploying to Render

1. **New +** → **Blueprint** → select this repo → **Apply**.
   `render.yaml` provisions the service, a 1 GB disk at `/var/data`, and
   `DB_PATH=/var/data/smint.db`.
2. Add secrets in the dashboard: `GEMINI_API_KEY`, `RESEND_API_KEY`.
3. Add the wildcard domain (see below).

Step-by-step with a troubleshooting table: **[docs/render-checklist.md](docs/render-checklist.md)**.

> The blueprint uses `plan: starter` on purpose. Render's **free plan cannot
> attach a persistent disk**, and every user's page lives in that SQLite file —
> on free the entire site would reset on each deploy. Budget for Starter, or
> port `app/db.py` to Render Postgres.

### Wildcard custom domain

In Render: **Settings → Custom Domains → Add** `*.sm.int.yt`.

Then at your DNS provider (for `*.sm.int.yt`):

| Type | Name | Value |
|---|---|---|
| CNAME | `*` | `your-service.onrender.com` |
| CNAME | `_acme-challenge` | `your-service.onrender.com` |

Render uses that `_acme-challenge` record to issue and auto-renew the **wildcard
TLS certificate** — this is why a wildcard needs two records rather than one.
Propagation is usually minutes.

Also add the apex (`sm.int.yt`) if you want the marketing/landing page on the
bare domain.

If you use Cloudflare, set those records to **DNS only** (grey cloud) until the
certificate is issued, otherwise validation can loop.

> **Hosting on Cloudflare?** Cloudflare can absolutely serve your domain, but it
> cannot host this app as written — Python Workers run on Pyodide (no threads, no
> persistent disk) and Containers have ephemeral storage. There is also a
> certificate catch: `sm.int.yt` is a second-level subdomain, so Cloudflare's
> free Universal SSL does **not** cover `*.sm.int.yt`. See
> **[docs/hosting-and-domains.md](docs/hosting-and-domains.md)** for the free
> setup that keeps `john.sm.int.yt` working, and the options if you want the
> orange cloud.

**CAA records:** if your domain has any, make sure both
`letsencrypt.org` and `digicert.com` are allowed for `issuewild`.

---

## AI design

`POST /api/ai/generate` takes `{prompt, current?}` and returns a complete page.

- The request is made **server-side** — the Gemini key never reaches the browser.
- Output is constrained with `responseSchema`, so the model can only return the
  exact page shape the renderer understands (theme from a fixed list, section
  types from a fixed list, capped string lengths).
- Everything is re-validated in `ai.sanitize()` — model output is never trusted.
- Rate limited per user and site-wide before the call is made.

### Sign-in email (Resend)

Only the **domain** needs verifying — recipients never do. The app posts to
Resend's `/emails` endpoint with `MAIL_FROM` as the sender, so:

1. Verify `sm.int.yt` in Resend (this adds the DKIM/SPF DNS records).
2. Set `RESEND_API_KEY` and `MAIL_FROM=Smint <login@sm.int.yt>` **in the Render
   dashboard** — a `.env` file is *not* read by hosts, only by local runs.
3. `/health` reports `"mail": true` when a key is present.

If `MAIL_FROM` is unset the app falls back to `onboarding@resend.dev`, which can
**only deliver to your own Resend account address** — fine for a self-test,
useless for visitors. If sending fails (403/422 = domain not verified, or the
`MAIL_FROM` address is not on that domain) the API returns `delivery: "failed"`
and **never** exposes the sign-in link; the link is written to the server log so
you can help a user manually.

**Privacy note:** on Gemini's free tier, Google may use prompts and responses to
improve their models. Don't feed it anything confidential, and mention this in
your own terms if you open the site to the public.

---

## Data model

| Table | Holds |
|---|---|
| `users` | email (unique), timestamps |
| `login_tokens` | SHA-256 hashes of single-use magic-link tokens, 20 min TTL |
| `sessions` | Hashed session tokens, 30 day TTL, `HttpOnly` cookie |
| `pages` | One row per user: slug (unique, case-insensitive), profile fields, theme, `sections` JSON, `published`, `views` |
| `subscribers` | Emails captured by `email_capture` blocks |
| `ai_usage` | Timestamps for rate limiting |

Tokens are stored **hashed**, magic links are **single-use**, and the session
cookie is `HttpOnly; SameSite=Lax` (plus `Secure` off localhost).

### Sections

`link`, `socials`, `text`, `header`, `embed_video`, `email_capture`.

Link clicks go through a same-origin hop (`/go/<section-id>?u=…&p=<slug>`) so
clicks are counted without JavaScript, then 302 to the destination. That hop only
redirects for pages that actually exist — it can't be used as an open redirect.

---

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/auth/request` | `{email}` → sends a magic link |
| `POST` | `/api/auth/verify` | `{token}` → sets the session cookie |
| `GET` | `/api/me` | Current user + page, or `{user: null}` |
| `POST` | `/api/page/claim` | `{slug}` → claim a name |
| `POST` | `/api/page` | Save page fields / sections / slug / published state |
| `DELETE` | `/api/page` | Delete the page and free the name |
| `POST` | `/api/ai/generate` | `{prompt}` → generated page |
| `POST` | `/api/subscribe` | `{slug, email}` from an email-capture block |
| `GET` | `/health` | `{ok, ai, base_domain}` |

---

## Layout

```
Dockerfile      # python:3.13-slim, used by Voroa (avoids Node misdetection)
app/
  server.py     # routing, auth, JSON API, Host-header tenant resolution
  db.py         # SQLite schema + queries
  ai.py         # Gemini client, schema, sanitising, demo generator
  page_view.py  # server-rendered public page + 6 themes
  static/
    index.html  # landing + claim + sign-in
    app.html    # dashboard / editor with live preview
render.yaml     # service + disk + env vars
```

## Security notes

- All user content is HTML-escaped at render time; only `http(s)` URLs are
  accepted, so no `javascript:` links.
- Reserved slugs (`api`, `www`, `app`, …) can't be claimed, so no page can
  shadow a route.
- Magic-link requests are rate limited per email (3 per 10 min) to stop inbox
  spam and token churn.
- There is no CSRF token; the API relies on `SameSite=Lax` cookies plus
  `Content-Type: application/json` (which blocks simple form-based CSRF). Add
  proper tokens before exposing an authenticated API to third parties.
