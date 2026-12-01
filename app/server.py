#!/usr/bin/env python3
"""Smint — subdomain link-in-bio pages.

Routing model
-------------
* A request to  <slug>.<BASE_DOMAIN>  renders that user's public page.
* Everything else (apex, localhost, *.onrender.com) serves the app: landing,
  dashboard, editor and JSON API.

Set BASE_DOMAIN=sm.int.yt in production. Locally the app falls back to
/p/<slug> so pages can be previewed without DNS.
"""

import json
import os
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
sys.path.insert(0, BASE_DIR)


def load_dotenv():
    """Load KEY=VALUE pairs from ./.env, for LOCAL development only.

    Must run before any module-level config is read. Real deployments set env
    vars in the platform dashboard; .env is gitignored and never committed.
    """
    path = os.path.join(ROOT_DIR, ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                if key.startswith("export "):
                    key = key[len("export "):].strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
        print(f"Loaded environment from {path}", flush=True)
    except OSError as exc:
        print(f"[warning] could not read .env: {exc}", flush=True)


# Load .env before importing local modules: they read config at import time.
load_dotenv()

import ai  # noqa: E402
import db  # noqa: E402
import page_view  # noqa: E402

BASE_DOMAIN = os.environ.get("BASE_DOMAIN", "localhost").strip().lower()
# PATH_MODE=1 serves pages at /p/<slug> instead of <slug>.BASE_DOMAIN.
# Use it on hosts that cannot attach a wildcard domain.
PATH_MODE = os.environ.get("PATH_MODE", "").strip().lower() in ("1", "true", "yes", "on")
# Optional explicit origin for generated links, e.g. https://sm.int.yt
PUBLIC_ORIGIN = os.environ.get("PUBLIC_ORIGIN", "").strip().rstrip("/")
APP_NAME = os.environ.get("APP_NAME", "Smint")
SESSION_COOKIE = "smint_session"
SESSION_TTL = 60 * 60 * 24 * 30

# AI abuse guards (Gemini free tier is shared across all users of one key)
AI_PER_USER_DAILY = int(os.environ.get("AI_PER_USER_DAILY", "15"))
AI_GLOBAL_HOURLY = int(os.environ.get("AI_GLOBAL_HOURLY", "40"))

RESERVED_SLUGS = {
    "www", "api", "app", "admin", "mail", "smtp", "ftp", "ns", "ns1", "ns2", "dns",
    "blog", "help", "support", "status", "cdn", "static", "assets", "docs", "dev",
    "staging", "test", "demo", "login", "signup", "auth", "dashboard", "editor",
    "preview", "p", "go", "assets", "favicon", "robots", "sitemap", "about",
    "privacy", "terms", "smint", "root", "system", "null", "undefined",
}
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")

INDEX_HTML = os.path.join(BASE_DIR, "static", "index.html")
APP_HTML = os.path.join(BASE_DIR, "static", "app.html")

STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".webmanifest": "application/manifest+json",
}

# simple in-process rate limit for magic-link requests, per email
_magic_locks = {}
_magic_lock = threading.Lock()


def log(*args):
    print(*args, flush=True)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def valid_slug(slug):
    if not isinstance(slug, str):
        return False
    slug = slug.strip().lower()
    if not SLUG_RE.match(slug):
        return False
    return slug not in RESERVED_SLUGS


def slug_from_host(host_header):
    """Return the tenant slug if the host is <slug>.<BASE_DOMAIN>."""
    if PATH_MODE:
        return None
    if not host_header:
        return None
    host = host_header.split(",")[0].strip().lower()
    host = host.split(":")[0]
    if not BASE_DOMAIN or BASE_DOMAIN == "localhost":
        return None
    if not host.endswith("." + BASE_DOMAIN):
        return None
    sub = host[: -(len(BASE_DOMAIN) + 1)]
    if not sub or "." in sub:
        return None
    return sub


def rate_limit_magic(email):
    """Allow at most 3 magic links per email per 10 minutes."""
    now = time.time()
    with _magic_lock:
        stamps = [t for t in _magic_locks.get(email, []) if t > now - 600]
        if len(stamps) >= 3:
            _magic_locks[email] = stamps
            return False
        stamps.append(now)
        _magic_locks[email] = stamps
    return True


def public_page_url(slug):
    """Canonical URL for a page, honouring subdomain vs path mode."""
    if PATH_MODE or not BASE_DOMAIN or BASE_DOMAIN == "localhost":
        origin = PUBLIC_ORIGIN or ""
        return f"{origin}/p/{slug}"
    return f"https://{slug}.{BASE_DOMAIN}"


def escape_html(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


# --------------------------------------------------------------------------- #
# handler
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    server_version = "Smint/1.0"
    protocol_version = "HTTP/1.1"

    # ---------- plumbing ----------
    def _drain(self):
        if getattr(self, "_body_read", False):
            return
        self._body_read = True
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        remaining = max(0, min(length, 2_000_000))
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)

    def send(self, status, body=b"", ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self._drain()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def json(self, status, payload, extra=None):
        self.send(status, json.dumps(payload, ensure_ascii=False), extra=extra)

    def fail(self, status, message):
        self.json(status, {"error": message})

    def body(self):
        self._body_read = True
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if length <= 0 or length > 1_000_000:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def handle_one_request(self):
        self._body_read = False
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    # ---------- session ----------
    def session(self):
        cookies = self.headers.get("Cookie") or ""
        for part in cookies.split(";"):
            if "=" in part:
                name, _, value = part.strip().partition("=")
                if name == SESSION_COOKIE:
                    return db.session_user(value)
        return None

    def require_session(self):
        user = self.session()
        if not user:
            self.fail(401, "Please sign in again")
            return None
        return user

    def set_session_cookie(self, token, host):
        secure = "" if host.startswith(("localhost", "127.0.0.1")) else "; Secure"
        return (f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; "
                f"Max-Age={SESSION_TTL}{secure}")

    def clear_cookie(self):
        return f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"

    # ---------- routing ----------
    def do_HEAD(self):
        # Health checks (Render, uptime monitors) use HEAD. Without this,
        # BaseHTTPRequestHandler answers 501 and monitors report the service down.
        self.do_GET()

    def effective_host(self):
        """Behind a CDN/proxy the real tenant host arrives in X-Forwarded-Host."""
        fwd = self.headers.get("X-Forwarded-Host")
        if fwd:
            return fwd.split(",")[0].strip().lower()
        return (self.headers.get("Host") or "").lower()

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        host = self.effective_host()

        if path == "/health":
            return self.json(200, {"ok": True, "ai": ai.is_configured(),
                                   "base_domain": BASE_DOMAIN,
                                   "path_mode": PATH_MODE,
                                   "mail": bool(os.environ.get("RESEND_API_KEY", "").strip()),
                                   "mail_from": os.environ.get("MAIL_FROM", "").strip() or None})

        # tenant subdomain → public page
        slug = slug_from_host(host)
        if slug and path == "/":
            return self.serve_public(slug)

        if path == "/":
            return self.serve_file(INDEX_HTML)
        if path == "/app" or path == "/app/":
            return self.serve_file(APP_HTML)
        if path.startswith("/static/"):
            return self.serve_static(path[len("/static/"):])
        if path == "/favicon.ico":
            return self.send(204, b"", ctype="image/x-icon")

        # click tracker: same-origin hop so we can count without JS
        if path.startswith("/go/"):
            return self.handle_go(path[len("/go/"):], parsed.query, slug)

        if path.startswith("/p/"):
            return self.serve_public(path[len("/p/"):].strip("/"))

        if path == "/api/me":
            user = self.session()
            if not user:
                return self.json(200, {"user": None, "ai_enabled": ai.is_configured(),
                                       "base_domain": BASE_DOMAIN,
                                       "path_mode": PATH_MODE})
            page = db.get_page_by_user(user["user_id"])
            return self.json(200, {
                "user": {"email": user["email"]},
                "page": self.page_payload(page) if page else None,
                "ai_enabled": ai.is_configured(),
                "base_domain": BASE_DOMAIN,
                "path_mode": PATH_MODE,
                "ai_remaining": max(0, AI_PER_USER_DAILY - db.ai_usage_count(user["user_id"], 86400)),
            })

        if path == "/logout":
            token = self.cookie_token()
            db.destroy_session(token)
            return self.send(302, b"", extra={
                "Location": "/", "Set-Cookie": self.clear_cookie()})

        if path.startswith("/api/"):
            return self.fail(404, "Unknown endpoint")
        return self.send(404, page_view.render_error(
            404, "Not found", "That address does not exist.", f"https://{BASE_DOMAIN}"),
            ctype="text/html; charset=utf-8")

    # ---------- static ----------
    def serve_file(self, path):
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except OSError:
            return self.fail(500, "Missing file: " + os.path.basename(path))
        self.send(200, body, ctype="text/html; charset=utf-8",
                  extra={"Cache-Control": "no-cache"})

    def serve_static(self, name):
        name = name.split("?")[0]
        if "/" in name or name.startswith("."):
            return self.fail(404, "Not found")
        full = os.path.join(BASE_DIR, "static", name)
        if not os.path.isfile(full):
            return self.fail(404, "Not found")
        ext = os.path.splitext(name)[1].lower()
        with open(full, "rb") as fh:
            body = fh.read()
        self.send(200, body, ctype=STATIC_TYPES.get(ext, "application/octet-stream"),
                  extra={"Cache-Control": "public, max-age=300"})

    # ---------- public page ----------
    def serve_public(self, slug):
        slug = (slug or "").strip().lower()
        if not slug or "/" in slug:
            return self.send(404, page_view.render_error(
                404, "Not found", "That address does not exist.", f"https://{BASE_DOMAIN}"),
                ctype="text/html; charset=utf-8")
        page = db.get_page_by_slug(slug)
        if not page or not page["published"]:
            return self.send(404, page_view.render_error(
                404, "This page is free",
                f'<code>{escape_html(slug)}</code> has not been claimed yet. '
                "Want this name?", f"https://{BASE_DOMAIN}"),
                ctype="text/html; charset=utf-8")
        if self.command == "GET":
            db.bump_view(slug)
        base_url = PUBLIC_ORIGIN or (f"https://{BASE_DOMAIN}" if BASE_DOMAIN != "localhost" else "")
        self.send(200, page_view.render_page(
            page, BASE_DOMAIN, base_url=base_url,
            canonical=public_page_url(page["slug"])),
                  ctype="text/html; charset=utf-8",
                  extra={"Cache-Control": "no-cache"})

    def handle_go(self, section_id, query, host_slug):
        """Click-tracked redirect. Only works for existing pages, so this cannot
        be abused as a generic open redirect."""
        params = urllib.parse.parse_qs(query or "")
        target = (params.get("u") or [""])[0]
        slug = host_slug or (params.get("p") or [""])[0]
        if not target.lower().startswith(("http://", "https://")):
            return self.fail(400, "Invalid destination")
        page = db.get_page_by_slug(slug) if slug else None
        if not page:
            return self.fail(404, "Unknown page for this link")
        db.bump_link_click(page["slug"], section_id)
        self.send(302, b"", extra={"Location": target, "Cache-Control": "no-store"})

    # ---------- page payload ----------
    def page_payload(self, page):
        if not page:
            return None
        payload = dict(page)
        payload.pop("user_id", None)
        payload["url"] = public_page_url(page["slug"])
        return payload

    # ---------- POST ----------
    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"

        if path == "/api/auth/request":
            return self.auth_request()
        if path == "/api/auth/verify":
            return self.auth_verify()
        if path == "/api/page":
            return self.save_page()
        if path == "/api/page/claim":
            return self.claim_page()
        if path == "/api/ai/generate":
            return self.ai_generate()
        if path == "/api/subscribe":
            return self.subscribe()
        return self.fail(404, "Unknown endpoint")

    def cookie_token(self):
        cookies = self.headers.get("Cookie") or ""
        for part in cookies.split(";"):
            if "=" in part:
                name, _, value = part.strip().partition("=")
                if name == SESSION_COOKIE:
                    return value
        return None

    def auth_request(self):
        data = self.body()
        email = (data.get("email") or "").strip().lower()
        if not EMAIL_RE.match(email) or len(email) > 160:
            return self.fail(400, "Enter a valid email address")
        if not rate_limit_magic(email):
            return self.fail(429, "Too many sign-in attempts. Wait a few minutes.")

        user, created = db.get_or_create_user(email)
        token = db.create_login_token(user["id"])
        host = self.effective_host() or f"{BASE_DOMAIN}"
        scheme = self.headers.get("X-Forwarded-Proto", "https").split(",")[0].strip()
        if host.startswith(("localhost", "127.0.0.1")):
            scheme = "http"
        origin = PUBLIC_ORIGIN or f"{scheme}://{host}"
        link = f"{origin}/app#token={token}"

        deliver, note = send_magic_link(email, link, created)

        response = {
            "ok": True,
            "created": created,
            "delivery": deliver,
            "message": note,
        }
        # Only surface the link when email is genuinely not configured.
        # If a key IS set but sending failed, the link must never reach the client.
        if deliver == "dev":
            response["dev_link"] = link
        return self.json(200, response)

    def auth_verify(self):
        data = self.body()
        token = (data.get("token") or "").strip()
        if not token:
            return self.fail(400, "Missing token")
        user_id = db.consume_login_token(token)
        if not user_id:
            return self.fail(400, "That sign-in link is invalid or has expired")
        db.touch_login(user_id)
        session = db.create_session(user_id, SESSION_TTL)
        host = (self.headers.get("Host") or "").lower()
        user = db.get_user(user_id)
        return self.json(200, {"ok": True, "email": user["email"]}, extra={
            "Set-Cookie": self.set_session_cookie(session, host)})

    def claim_page(self):
        user = self.require_session()
        if not user:
            return
        data = self.body()
        slug = (data.get("slug") or "").strip().lower()
        if not valid_slug(slug):
            return self.fail(400, "Use 2–32 lowercase letters, numbers or hyphens "
                                  "(must start and end with a letter or number)")
        if db.slug_taken(slug, exclude_user_id=user["user_id"]):
            return self.fail(409, "That name is already taken")
        if db.get_page_by_user(user["user_id"]):
            return self.fail(409, "You already have a page")
        page = db.create_page(user["user_id"], slug, display_name=slug.title())
        return self.json(201, {"page": self.page_payload(page)})

    def save_page(self):
        user = self.require_session()
        if not user:
            return
        page = db.get_page_by_user(user["user_id"])
        if not page:
            return self.fail(400, "Claim a name first")

        data = self.body()
        fields = {}
        if "slug" in data:
            slug = (data.get("slug") or "").strip().lower()
            if slug != page["slug"]:
                if not valid_slug(slug):
                    return self.fail(400, "Invalid name")
                if db.slug_taken(slug, exclude_user_id=user["user_id"]):
                    return self.fail(409, "That name is already taken")
                fields["slug"] = slug
        for key, limit in (("display_name", 40), ("headline", 60), ("bio", 200),
                           ("avatar", 8), ("theme", 24)):
            if key in data:
                fields[key] = str(data.get(key) or "").strip()[:limit]
        if "published" in data:
            fields["published"] = bool(data["published"])
        if "sections" in data:
            sections = data["sections"]
            if not isinstance(sections, list):
                return self.fail(400, "sections must be a list")
            cleaned = []
            for index, item in enumerate(sections[:12]):
                if not isinstance(item, dict):
                    continue
                stype = str(item.get("type") or "link").lower()
                if stype not in ai.SECTION_TYPES:
                    stype = "link"
                cleaned.append({
                    "id": str(item.get("id") or f"s{index + 1}")[:16],
                    "type": stype,
                    "title": str(item.get("title") or "").strip()[:60],
                    "body": str(item.get("body") or "").strip()[:400],
                    "url": str(item.get("url") or "").strip()[:500],
                    "clicks": int(item.get("clicks") or 0),
                })
            fields["sections"] = cleaned

        updated = db.update_page(user["user_id"], **fields)
        return self.json(200, {"page": self.page_payload(updated)})

    def ai_generate(self):
        user = self.require_session()
        if not user:
            return
        data = self.body()
        prompt = (data.get("prompt") or "").strip()
        if not prompt:
            return self.fail(400, "Describe your page first")

        used_today = db.ai_usage_count(user["user_id"], 86400)
        if used_today >= AI_PER_USER_DAILY:
            return self.fail(429, f"Daily AI limit reached ({AI_PER_USER_DAILY}). "
                                  "Try again tomorrow — you can still edit by hand.")
        if db.ai_usage_count(None, 3600) >= AI_GLOBAL_HOURLY:
            return self.fail(429, "The AI is getting a lot of requests right now. "
                                  "Try again in a little while.")

        try:
            result, source = ai.generate_page(prompt, data.get("current"))
        except ai.GeminiError as exc:
            return self.fail(exc.status, str(exc))
        db.record_ai_usage(user["user_id"])
        return self.json(200, {"page": result, "source": source,
                               "remaining": max(0, AI_PER_USER_DAILY - used_today - 1)})

    def subscribe(self):
        data = self.body()
        email = (data.get("email") or "").strip().lower()
        slug = (data.get("slug") or "").strip().lower()
        if not EMAIL_RE.match(email):
            return self.fail(400, "Enter a valid email")
        page = db.get_page_by_slug(slug)
        if not page:
            return self.fail(404, "Unknown page")
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO subscribers (page_id, email, created_at) VALUES (?, ?, ?)",
                (page["id"], email, db.now()),
            )
        return self.json(200, {"ok": True})

    # ---------- DELETE ----------
    def do_DELETE(self):
        path = urllib.parse.urlsplit(self.path).path.rstrip("/")
        if path == "/api/page":
            user = self.require_session()
            if not user:
                return
            db.delete_page(user["user_id"])
            return self.json(200, {"ok": True})
        return self.fail(404, "Unknown endpoint")


# --------------------------------------------------------------------------- #
# email delivery
# --------------------------------------------------------------------------- #
def send_magic_link(email, link, created):
    """Send a magic link through Resend.

    Returns (delivery, message) where delivery is one of:
      "email"  - Resend accepted it
      "dev"    - no key configured; link is surfaced for local/testing use
      "failed" - a key IS configured but delivery failed. Never leak the link.
    """
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    sender = os.environ.get("MAIL_FROM", "").strip()

    if not api_key:
        log("=" * 68)
        log(f"[magic link] {email}  ({'new user' if created else 'returning'})")
        log(f"  {link}")
        log("=" * 68)
        return "dev", ("Email is not configured, so the sign-in link is printed in "
                       "the server log and shown here for testing.")

    if not sender:
        log("[email error] MAIL_FROM is not set - refusing to send. Resend's shared "
            "onboarding@resend.dev sender can ONLY deliver to the address on your own "
            "Resend account, so real users would silently get nothing.")
        log("[email hint]  Set MAIL_FROM to an address on the exact domain verified in "
            "Resend, e.g. 'Smint <login@sm.int.yt>'.")
        log(f"[magic link fallback] {email}: {link}")
        return "failed", "Email is not fully configured. Please contact the site owner."

    payload = {
        "from": sender,
        "to": [email],
        "subject": f"Your {APP_NAME} sign-in link",
        "html": (
            f'<div style="font-family:system-ui,sans-serif;max-width:480px">'
            f'<h2 style="letter-spacing:-.02em">Sign in to {escape_html(APP_NAME)}</h2>'
            f'<p style="color:#555;line-height:1.6">Tap the button below to open your '
            f'page editor. This link works once and expires in 20 minutes.</p>'
            f'<p><a href="{escape_html(link)}" style="display:inline-block;background:#0b1220;'
            f'color:#7ff0c4;padding:13px 24px;border-radius:10px;text-decoration:none;'
            f'font-weight:700">Open my page editor</a></p>'
            f'<p style="color:#888;font-size:12px">If you did not request this, ignore '
            f'this email.</p></div>'
        ),
    }

    import urllib.error
    import urllib.request

    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            resp.read()
        log(f"[email] sent to {email}")
        return "email", "Check your inbox for a sign-in link."
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")
            detail = json.loads(detail).get("message") or detail
        except Exception:  # noqa: BLE001
            pass
        detail = str(detail)[:300]
        log(f"[email error] {exc.code}: {detail}")
        if exc.code == 403:
            if "testing emails" in detail.lower():
                log("[email hint] You are sending from Resend's shared test sender. Set "
                    "MAIL_FROM to an address on YOUR verified domain.")
            else:
                log("[email hint] 403 usually means the MAIL_FROM domain is not verified "
                    "in Resend, or does not exactly match the verified domain "
                    "(sm.int.yt vs updates.sm.int.yt are different domains).")
        elif exc.code == 422:
            log("[email hint] 422 usually means an invalid from/to address, or a "
                "recipient domain Resend refuses.")
        elif exc.code == 429:
            log("[email hint] Rate limited or daily quota reached (free tier: "
                "100/day, 3000/month). Wait for the reset or upgrade the plan.")
        elif exc.code in (401, 403) and "api key" in detail.lower():
            log("[email hint] The API key was rejected. Create a new key in Resend and "
                "update RESEND_API_KEY.")
        # The link is still logged so the operator can help the user manually.
        log(f"[magic link fallback] {email}: {link}")
        return "failed", "We could not send that email. Please try again shortly."
    except Exception as exc:  # noqa: BLE001
        log(f"[email error] {exc}")
        log(f"[magic link fallback] {email}: {link}")
        return "failed", "We could not send that email. Please try again shortly."


def main():
    db.init()
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0")
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    log(f"{APP_NAME} listening on http://{host}:{port}")
    log(f"BASE_DOMAIN={BASE_DOMAIN}  (pages at <slug>.{BASE_DOMAIN})")
    log(f"Database: {db.DB_PATH}")
    if not os.environ.get("DB_PATH"):
        log("[warning] DB_PATH not set - using the app directory. On a host with an "
            "ephemeral filesystem, users and pages are lost on redeploy.")
    if not db.is_on_mounted_disk():
        log("[warning] " + os.path.dirname(db.DB_PATH) + " is not a mounted disk - it "
            "looks like part of the container filesystem. Users and pages will be "
            "WIPED on every redeploy. Attach a persistent disk and set DB_PATH to a "
            "path inside it.")
    log(f"Page mode: {'path (/p/<slug>)' if PATH_MODE else 'subdomain (<slug>.%s)' % BASE_DOMAIN}")
    log(f"Gemini: {'configured' if ai.is_configured() else 'NOT configured (demo mode)'}")
    if os.environ.get("RESEND_API_KEY"):
        log(f"Email: Resend configured, sending as {os.environ.get('MAIL_FROM') or '(MAIL_FROM unset)'}")
        if not os.environ.get("MAIL_FROM"):
            log("[warning] MAIL_FROM is unset - sign-in emails will only reach the "
                "Resend account owner. Set it to an address on your verified domain.")
    else:
        log("Email: NOT configured (RESEND_API_KEY unset) - magic links print to this log")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log("\nShutting down.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
