# Render deployment checklist

Target setup: **Render hosts the app, Cloudflare serves DNS.**
Pages stay on `john.sm.int.yt`. No code changes needed.

---

## 1. Create the service

Render Dashboard → **New +** → **Web Service** → connect `Sadab-Munshi/smint`.

Render detects the `Dockerfile` and switches to the **Docker** runtime
automatically — that's the reliable path, because it skips stack detection
entirely (otherwise the HTML/JS assets can get this repo misread as a Node app,
which then runs `npm start` and crashes on repeat).

| Setting | Value |
|---|---|
| Language / Runtime | **Docker** (auto-detected — leave it) |
| Dockerfile path | `./Dockerfile` |
| Build command | **empty** |
| Start command | **empty** (the image's `CMD` is authoritative) |
| Instance type | **Starter** if you want a disk — free can't attach one |
| Health check path | `/health` |

Optional later: **New + → Blueprint** with `render.yaml` for the same setup as code.

Verify: open `https://<service>.onrender.com/health` → `{"ok": true, "ai": false, ...}`

---

## 2. Add your secrets

Dashboard → your service → **Environment**:

| Key | Where to get it | Required? |
|---|---|---|
| `GEMINI_API_KEY` | aistudio.google.com/apikey | Optional — demo mode without it |
| `RESEND_API_KEY` | resend.com → API Keys | **Yes for real users** |
| `MAIL_FROM` | must be a verified Resend sender | Yes, if using Resend |
| `DB_PATH` | `/var/data/smint.db` | **Yes** if you attached a disk |
| `BASE_DOMAIN` | `sm.int.yt` | Yes, for subdomain pages |
| `PUBLIC_ORIGIN` | `https://sm.int.yt` | Recommended — pins link/canonical URLs |
| `PATH_MODE` | `1` | Only if you can't attach a wildcard domain |

Without `RESEND_API_KEY`, sign-in links print to the Render **Logs** tab and are
also returned to the browser. Fine for you, unusable for visitors.

Save → Render redeploys automatically.

---

## 3. Point DNS at Render (Cloudflare)

In Cloudflare DNS for `int.yt`, add three records — all **DNS only (grey cloud)**:

| Type | Name | Content |
|---|---|---|
| CNAME | `*` | `<service>.onrender.com` |
| CNAME | `_acme-challenge` | `<service>.onrender.com` |
| CNAME | `sm` | `<service>.onrender.com` |

> **Grey cloud, not orange.** Render must answer `_acme-challenge` directly to
> issue the wildcard certificate. Proxying it breaks issuance.

`*.sm.int.yt` is a second-level subdomain, so Cloudflare's free Universal SSL
does not cover it — that's exactly why TLS must terminate at Render here.

---

## 4. Add the custom domains in Render

Dashboard → **Settings** → **Custom Domains**:

1. `*.sm.int.yt`
2. `sm.int.yt`

Wait until both show **Verified** and the certificate is issued (a few minutes).

---

## 5. Verify

```bash
# landing page
curl -I https://sm.int.yt

# a real page (after signing up once)
curl -I https://sadab.sm.int.yt

# health
curl https://sm.int.yt/health
```

All three should return `200`, with a valid certificate and no warnings.

Then sign in at `https://sm.int.yt`, claim a name, and generate a page.

---

## Common failures

| Symptom | Cause | Fix |
|---|---|---|
| `NET::ERR_CERT_COMMON_NAME_INVALID` on `x.sm.int.yt` | Only `sm.int.yt` added, wildcard missing | Add `*.sm.int.yt` in Render |
| Wildcard domain stuck **Unverified** | `_acme-challenge` is proxied or missing | Grey-cloud that record |
| Certificate never issues | Zone has CAA records blocking the CA | Allow `letsencrypt.org` + `digicert.com`, incl. `issuewild` |
| Redirect loop / 525 | Cloudflare SSL mode | Set **Full (strict)** |
| Every page 404s | `BASE_DOMAIN` mismatch | Must be `sm.int.yt` |
| Everything resets after a deploy | Free plan, or disk not mounted | `plan: starter` + disk at `/var/data` + `DB_PATH=/var/data/smint.db` |
| Sign-in link never arrives | `RESEND_API_KEY` unset or `MAIL_FROM` unverified | Set both; check Render Logs |
| AI returns demo pages | `GEMINI_API_KEY` unset | Add it; `/health` should show `"ai": true` |

---

## After it's live

- **Rotate the Gemini key** if it was ever pasted into a chat.
- Gemini's free tier is shared by every user of your key: keep
  `AI_PER_USER_DAILY` (default 15) and `AI_GLOBAL_HOURLY` (default 40) in place.
- Free-tier prompts may be used to improve Google's models — mention this in
  your own terms before opening the site to the public.
- Back up the database periodically: it's a single file at
  `/var/data/smint.db` on the disk.
