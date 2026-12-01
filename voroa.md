# Deploying Smint on Voroa

Voroa (getvoroa.com) runs in **Mumbai** with a genuinely usable free tier — and
unlike Render's free plan it has **persistent disks**, which is the one thing this
app cannot work without.

---

## Free tier, and what it means for Smint

| Voroa free | Smint impact |
|---|---|
| 0.1 vCPU, 512 MB RAM | Fine. The app is stdlib Python serving one SQLite file. |
| 512 MB disk | Fine. A few thousand pages is a couple of MB. |
| 750 instance hours/month | Enough for one always-on service (~744 h in a 31-day month). |
| **No cold starts** | Better than Render free, which sleeps after idle. |
| 2 custom domains | Exactly what you need — **but see the wildcard caveat below**. |
| 5 GB bandwidth | Fine to start; pages are ~8 KB each. |
| Managed Postgres, Key Value | Available free — a later upgrade path if you outgrow SQLite. |

---

## The one thing to check: wildcard domains

Per-user subdomains (`john.sm.int.yt`) require the host to let you attach a
**wildcard** custom domain (`*.sm.int.yt`), because DNS wildcards and TLS
wildcards are separate things — a `*` DNS record alone gives you a certificate
error on every subdomain.

The free plan's **2 custom domains** would happily cover `sm.int.yt` and
`*.sm.int.yt` as those two slots. **Confirm wildcard support with Voroa before
relying on it** — if wildcards aren't supported, you get path mode instead, which
needs no wildcard at all.

Two paths, pick after you check:

### Path A — wildcard works → keep real subdomains

```
BASE_DOMAIN=sm.int.yt
PUBLIC_ORIGIN=https://sm.int.yt
DB_PATH=/var/data/smint.db
```

Add `*.sm.int.yt` and `sm.int.yt` as custom domains in Voroa. Pages live at
`john.sm.int.yt`.

### Path B — no wildcard → path mode (no code change, just config)

```
PATH_MODE=1
PUBLIC_ORIGIN=https://sm.int.yt
DB_PATH=/var/data/smint.db
```

Add only `sm.int.yt` as a custom domain. Pages live at `sm.int.yt/p/john`.
Everything else works identically — AI build, editor, themes, click tracking,
email capture. Only the URL shape changes.

> `PATH_MODE` is designed for exactly this. Set it and the app stops looking for
> tenant subdomains, generates `/p/<slug>` links and canonical tags, and the
> editor shows the path instead of a subdomain.

---

## Deploy steps

1. **Push** — the repo is already on GitHub (`Sadab-Munshi/smint`).
2. **Voroa dashboard → New service → Web service → connect the repo.**
3. **Runtime:** Python. If it asks, the start command is:
   ```
   python3 app/server.py
   ```
   and the build command is `pip install -r requirements.txt` (a no-op — there
   are no dependencies).
4. **Attach a persistent disk** and mount it at `/var/data`.
   Without this, `smint.db` lives on an ephemeral filesystem and every user's
   page disappears on redeploy.
5. **Environment variables:**

   | Key | Value |
   |---|---|
   | `BASE_DOMAIN` | `sm.int.yt` |
   | `PUBLIC_ORIGIN` | `https://sm.int.yt` |
   | `DB_PATH` | `/var/data/smint.db` |
   | `PATH_MODE` | `1` *(only if wildcards aren't supported)* |
   | `GEMINI_API_KEY` | from aistudio.google.com/apikey |
   | `GEMINI_MODEL` | `gemini-2.5-flash` |
   | `RESEND_API_KEY` | from resend.com |
   | `MAIL_FROM` | `Smint <login@sm.int.yt>` |
   | `AI_PER_USER_DAILY` | `15` |
   | `AI_GLOBAL_HOURLY` | `40` |

   `PORT` is injected by the platform; don't set it.
6. **Custom domain** → add `sm.int.yt` (and `*.sm.int.yt` only if Path A).
   Voroa issues and renews the certificate.
7. **Point DNS** at Voroa from your registrar/Cloudflare as their dashboard
   instructs.
8. **Verify:**
   ```bash
   curl https://sm.int.yt/health
   # {"ok": true, "ai": true, "base_domain": "sm.int.yt"}
   ```

---

## Memory notes

512 MB is plenty, but two things are worth knowing:

- SQLite runs in WAL mode, so you'll see `smint.db-wal` next to `smint.db`.
  Back up the `.db` file when the service is idle, or use SQLite's `.backup`
  command — copying a live WAL database can miss recent writes.
- The Gemini call is a blocking `urllib` request with a 45 s timeout. Under
  concurrent AI builds that holds a thread each. `AI_GLOBAL_HOURLY` (default 40)
  keeps that bounded, which also keeps you inside 512 MB.

## If you outgrow the free disk

Voroa's free **managed Postgres** is the natural upgrade. `app/db.py` is the
only file that touches SQLite — swapping it for `psycopg` there is a contained
change. Say the word and I'll do it.

## Coming from Render

Nothing to change in the code. The `render.yaml` in this repo is ignored by
Voroa; the env vars above are the whole configuration. If you've already created
a Render service, you can simply stop it.
