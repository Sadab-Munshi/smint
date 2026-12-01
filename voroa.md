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

## ⚠️ Runtime detection fails — use the Dockerfile

Voroa auto-detects the stack and gets this repo **wrong**: the build log says
`==> Using Node.js 20`, so it runs `npm start`, which exits immediately →
*"your service started and then exited repeatedly."*

The repo has no `package.json`; the detector is tripped by the HTML/JS assets.
Changing only the start command is not enough either — a Node image usually has
no `python3` on the PATH at all. The repo therefore ships a **Dockerfile**, which
makes the runtime unambiguous.

### Use the Docker runtime

> **This is the same fix that worked on Render:** a web service there
> auto-detected the Dockerfile and deployed successfully. Docker sidesteps stack
> detection on every host that supports it.

1. Voroa → your service → **Settings**.
2. Set **Runtime = Docker** (it builds from `Dockerfile` at the repo root).
3. **Clear your custom Build Command** — the Dockerfile handles it. A custom
   build command is also what caused Voroa's warning about dependencies being
   installed twice.
4. Leave **Start Command empty** — the image's `CMD` is authoritative.

Then redeploy. Expected log:

```
==> Building from Dockerfile
==> Deploying
==> Your service is live
```

and the app's own startup lines:

```
Smint listening on http://0.0.0.0:8000
Database: /var/data/smint.db
Page mode: subdomain (<slug>.sm.int.yt)
Gemini: configured
```

### If you'd rather stay on the Python runtime

Only works if the image actually ships Python. Set explicitly:

| Setting | Value |
|---|---|
| Build command | *(empty)* |
| Start command | `python3 app/server.py` |
| `PYTHON_VERSION` env | `3.13.0` |

If it still says `Using Node.js 20`, there is no Python in the image — go back
to the Docker runtime.

## Non-Docker deploy steps

1. **Push** — the repo is already on GitHub (`Sadab-Munshi/smint`).
2. **Voroa dashboard → New service → Web service → connect the repo.**
3. **Runtime:** Docker (see above) — otherwise Python with the start command
   `python3 app/server.py`.
4. **Attach a persistent disk** and mount it at `/var/data`.
   **Make sure `DB_PATH` points inside it** — the app now runs a write probe at
   boot and exits with a clear message if the path is unusable.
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

## Container notes

- The image is `python:3.13-slim` + the app. Roughly 130 MB pulled; Voroa's
  reported 473 MB was mostly the Node toolchain it no longer needs.
- `DB_PATH` defaults to `/app/data/smint.db` **inside the container**, which is
  ephemeral. Always override it with a path on the mounted disk.
- The `CMD` creates the database directory before starting, so a freshly
  formatted disk works on first boot.
- `PORT` defaults to 8000 in the image; Voroa injects its own and the app
  honours it.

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
