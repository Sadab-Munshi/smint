# Hosting & custom domains — Cloudflare

Short version:

- **Can Cloudflare serve your domain?** Yes, and there's a free path that keeps
  `john.sm.int.yt` exactly as designed.
- **Can Cloudflare host this app?** Not as written. Workers and Containers both
  rule out the SQLite-on-disk design. Details below.

---

## Part 1 — The domain (this is the easy part)

### The trap: `sm.int.yt` is a *second-level* subdomain

Cloudflare's free **Universal SSL** certificate covers only:

```
int.yt          ← apex
*.int.yt        ← one level deep  →  john.int.yt  ✅
```

It does **not** cover `*.sm.int.yt`. So `john.sm.int.yt` is not covered by the
free certificate, and a Cloudflare certificate that *does* cover it requires
**Advanced Certificate Manager** (roughly $10/month per zone).

That single fact drives all three options below.

### Option A — Keep `john.sm.int.yt`, free, no code change ✅ recommended

Keep Render terminating TLS for user pages. Cloudflare is only your DNS
provider for those records (**grey cloud / DNS only**), so Cloudflare's
certificate coverage never enters the picture — Render issues the wildcard cert.

DNS records at Cloudflare:

| Type | Name | Content | Proxy |
|---|---|---|---|
| CNAME | `*` | `your-service.onrender.com` | **DNS only** (grey) |
| CNAME | `_acme-challenge` | `your-service.onrender.com` | **DNS only** (grey) |
| CNAME | `sm` | `your-service.onrender.com` | DNS only (landing page) |

Then in Render: **Settings → Custom Domains → add `*.sm.int.yt`**.

- Cost: **$0**
- Keeps `john.sm.int.yt`
- Loses: Cloudflare's proxy features for user pages (WAF, caching, bot fight,
  hiding the origin) — those need the orange cloud, which needs the cert.

### Option B — Orange cloud on `*.sm.int.yt`

Same as A, but switch the records to **Proxied** (orange). This requires
**Advanced Certificate Manager** so Cloudflare has a cert for `*.sm.int.yt`
(~$10/mo). You then get caching, WAF rules and rate limiting in front of every
user page.

### Option C — Drop the `sm.` level, free with full proxy

Move pages to `john.int.yt` (first-level, covered by Universal SSL). Then the
`*.int.yt` record can be proxied on the free plan, and `sm.int.yt` can stay as
the marketing/landing hostname.

- Cost: **$0**, full Cloudflare proxy
- Costs you the `sm.` namespace

---

## Part 2 — Hosting the app on Cloudflare

### Why Workers can't run this app as written

Cloudflare Python Workers are GA, but they run **Pyodide — CPython compiled to
WebAssembly** inside a V8 isolate. That environment has hard constraints:

| Constraint | Impact on Smint |
|---|---|
| `threading` / `multiprocessing` "can be imported but are not functional" | `ThreadingHTTPServer` cannot work |
| Ephemeral filesystem | `sqlite3` writing to `data/smint.db` has nowhere to persist |
| 128 MB memory per isolate | Tight for a long-lived app process |
| 10 ms CPU/request (free), 5 min (paid) | Our request handlers are fine, but the model changes |
| No native extensions unless Wasm-built | Rules out most drop-in swaps |

Porting is not a deploy — it's a rewrite: Drop `http.server`, use a Worker
handler (or FastAPI on Workers); replace SQLite with **D1**; replace the
filesystem with **R2/KV**; make every handler `async def`; and re-test the
magic-link and Gemini flows. Budget a few days, not an hour.

### Why Containers don't solve it either

Cloudflare Containers would run the code unchanged (it's just a Docker image),
but:

- **Requires Workers Paid — $5/month minimum, no free tier.**
- **Disk is ephemeral: "a fresh FS after each sleep."** Your SQLite database is
  exactly what must not be ephemeral.
- Always-on is expensive: a 4 GiB instance running 24/7 is roughly **$80/month**
  all-in, versus ~$7–15 for a small always-on PaaS.

You could keep SQLite in a Durable Object (SQLite-backed storage) or move to D1,
but then you're back to the porting work in the table above.

### What Cloudflare is genuinely good for here

| Use Cloudflare for | Why |
|---|---|
| DNS for `sm.int.yt` | Free, fast, instant TTL changes |
| Caching + WAF in front of the landing page | Free and effective |
| Rate limiting at the edge | Stops AI-endpoint abuse before it reaches Render |
| Health-check / uptime routing | Keep a warm backup origin |

So: **Render runs the app, Cloudflare fronts the domain.** That's the cheapest
combination that keeps `john.sm.int.yt` working today with no code changes.

---

## Checklist for Option A

1. Add `sm.int.yt` as a zone in Cloudflare; switch the registrar's nameservers.
2. Add the three records in the table above as **DNS only**.
3. In Render: add `*.sm.int.yt` as a custom domain, then `sm.int.yt`.
4. Wait for Render to show both as **Verified** and the certificate as issued
   (this can take a few minutes; the `_acme-challenge` record is what makes the
   wildcard cert work).
5. `curl -I https://john.sm.int.yt` → expect `200`.
6. Keep `BASE_DOMAIN=sm.int.yt` in Render.

### Gotchas

- **Do not proxy the `_acme-challenge` record.** Render must reach it directly
  or wildcard certificate issuance fails.
- If the zone has **CAA records**, allow `letsencrypt.org` and `digicert.com`,
  including `issuewild`.
- A wildcard cert only covers **one** level. `a.b.sm.int.yt` will not resolve to
  a tenant page — the app deliberately ignores it.
- Cloudflare in front of Render with a proxied record needs SSL mode
  **Full (strict)**, or you get redirect loops.
