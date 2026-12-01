"""SQLite storage for Smint — users, magic-link tokens, sessions, pages."""

import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "data", "smint.db"))

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    email       TEXT NOT NULL UNIQUE,
    created_at  REAL NOT NULL,
    last_login  REAL
);

CREATE TABLE IF NOT EXISTS login_tokens (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  TEXT NOT NULL UNIQUE,
    created_at  REAL NOT NULL,
    expires_at  REAL NOT NULL,
    used_at     REAL
);
CREATE INDEX IF NOT EXISTS idx_tokens_hash ON login_tokens(token_hash);

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  TEXT NOT NULL UNIQUE,
    created_at  REAL NOT NULL,
    expires_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_hash ON sessions(token_hash);

CREATE TABLE IF NOT EXISTS pages (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    slug          TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT NOT NULL DEFAULT '',
    headline      TEXT NOT NULL DEFAULT '',
    bio           TEXT NOT NULL DEFAULT '',
    avatar        TEXT NOT NULL DEFAULT '🙂',
    theme         TEXT NOT NULL DEFAULT 'midnight',
    sections      TEXT NOT NULL DEFAULT '[]',
    published     INTEGER NOT NULL DEFAULT 1,
    views         INTEGER NOT NULL DEFAULT 0,
    created_at    REAL NOT NULL,
    updated_at    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pages_slug ON pages(slug);

CREATE TABLE IF NOT EXISTS subscribers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id     INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    email       TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_subs_page ON subscribers(page_id);

CREATE TABLE IF NOT EXISTS ai_usage (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_usage ON ai_usage(created_at);
"""


def is_on_mounted_disk():
    """Heuristic: is DB_PATH inside a volume, or the container's own filesystem?

    A mount point reports a different device than its parent directory. This
    catches the common failure where DB_PATH points at a directory that merely
    exists (created by the container) rather than a real attached disk.
    """
    directory = os.path.dirname(os.path.abspath(DB_PATH)) or "/"
    parent = os.path.dirname(directory) or "/"
    try:
        return os.stat(directory).st_dev != os.stat(parent).st_dev
    except OSError:
        return False


def preflight():
    """Fail early, with an actionable message, if the DB location is unusable."""
    directory = os.path.dirname(DB_PATH) or "."
    try:
        os.makedirs(directory, exist_ok=True)
    except OSError as exc:
        raise SystemExit(
            f"[fatal] cannot create the database directory {directory!r}: {exc}\n"
            "        Set DB_PATH to a writable location, e.g. DB_PATH=/var/data/smint.db\n"
            "        and make sure a persistent disk is mounted there."
        ) from exc
    probe = os.path.join(directory, ".smint-write-probe")
    try:
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.unlink(probe)
    except OSError as exc:
        raise SystemExit(
            f"[fatal] {directory!r} is not writable: {exc}\n"
            "        The platform mounts disks with their own ownership; point DB_PATH\n"
            "        at the disk mount path (e.g. /var/data/smint.db)."
        ) from exc


@contextmanager
def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init():
    preflight()
    with connect() as conn:
        conn.executescript(SCHEMA)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def now():
    return time.time()


def _row(row):
    return dict(row) if row is not None else None


def hash_token(token):
    """Tokens are stored hashed; a DB leak must not grant logins."""
    import hashlib

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# users / auth
# --------------------------------------------------------------------------- #
def get_or_create_user(email):
    email = email.strip().lower()
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row:
            return _row(row), False
        cur = conn.execute(
            "INSERT INTO users (email, created_at) VALUES (?, ?)", (email, now())
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row(row), True


def get_user(user_id):
    with connect() as conn:
        return _row(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def touch_login(user_id):
    with connect() as conn:
        conn.execute("UPDATE users SET last_login = ? WHERE id = ?", (now(), user_id))


def create_login_token(user_id, ttl=1200):
    token = secrets.token_urlsafe(32)
    with connect() as conn:
        conn.execute(
            "INSERT INTO login_tokens (user_id, token_hash, created_at, expires_at)"
            " VALUES (?, ?, ?, ?)",
            (user_id, hash_token(token), now(), now() + ttl),
        )
    return token


def consume_login_token(token):
    """Single-use: mark used and return the user id, or None if invalid."""
    th = hash_token(token)
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM login_tokens WHERE token_hash = ?", (th,)
        ).fetchone()
        if not row or row["used_at"] is not None or row["expires_at"] < now():
            return None
        conn.execute("UPDATE login_tokens SET used_at = ? WHERE id = ?", (now(), row["id"]))
        return row["user_id"]


def create_session(user_id, ttl=60 * 60 * 24 * 30):
    token = secrets.token_urlsafe(32)
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (user_id, token_hash, created_at, expires_at)"
            " VALUES (?, ?, ?, ?)",
            (user_id, hash_token(token), now(), now() + ttl),
        )
    return token


def session_user(token):
    if not token:
        return None
    with connect() as conn:
        row = conn.execute(
            "SELECT s.user_id, u.email FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash = ? AND s.expires_at > ?",
            (hash_token(token), now()),
        ).fetchone()
        return _row(row)


def destroy_session(token):
    if not token:
        return
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))


# --------------------------------------------------------------------------- #
# pages
# --------------------------------------------------------------------------- #
def _hydrate(row):
    if row is None:
        return None
    page = dict(row)
    try:
        page["sections"] = json.loads(page.get("sections") or "[]")
    except (json.JSONDecodeError, TypeError):
        page["sections"] = []
    page["published"] = bool(page.get("published"))
    return page


def get_page_by_slug(slug):
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM pages WHERE slug = ? COLLATE NOCASE", (slug,)
        ).fetchone()
        return _hydrate(row)


def get_page_by_user(user_id):
    with connect() as conn:
        row = conn.execute("SELECT * FROM pages WHERE user_id = ?", (user_id,)).fetchone()
        return _hydrate(row)


def slug_taken(slug, exclude_user_id=None):
    with connect() as conn:
        row = conn.execute(
            "SELECT user_id FROM pages WHERE slug = ? COLLATE NOCASE", (slug,)
        ).fetchone()
    if not row:
        return False
    return row["user_id"] != exclude_user_id


def create_page(user_id, slug, display_name="", headline="", bio="", avatar="🙂",
                theme="midnight", sections=None):
    with connect() as conn:
        conn.execute(
            "INSERT INTO pages (user_id, slug, display_name, headline, bio, avatar, theme,"
            " sections, published, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (user_id, slug, display_name, headline, bio, avatar, theme,
             json.dumps(sections or []), now(), now()),
        )
        row = conn.execute("SELECT * FROM pages WHERE user_id = ?", (user_id,)).fetchone()
        return _hydrate(row)


def update_page(user_id, **fields):
    allowed = {"slug", "display_name", "headline", "bio", "avatar", "theme",
               "sections", "published"}
    sets, values = [], []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key == "sections":
            value = json.dumps(value)
        if key == "published":
            value = 1 if value else 0
        sets.append(f"{key} = ?")
        values.append(value)
    if not sets:
        return get_page_by_user(user_id)
    sets.append("updated_at = ?")
    values.append(now())
    values.append(user_id)
    with connect() as conn:
        conn.execute(f"UPDATE pages SET {', '.join(sets)} WHERE user_id = ?", values)
        row = conn.execute("SELECT * FROM pages WHERE user_id = ?", (user_id,)).fetchone()
        return _hydrate(row)


def delete_page(user_id):
    with connect() as conn:
        conn.execute("DELETE FROM pages WHERE user_id = ?", (user_id,))


def bump_view(slug):
    with connect() as conn:
        conn.execute("UPDATE pages SET views = views + 1 WHERE slug = ?", (slug,))


def bump_link_click(slug, section_id):
    """Increment a section's click counter inside the sections JSON."""
    with connect() as conn:
        row = conn.execute(
            "SELECT sections FROM pages WHERE slug = ? COLLATE NOCASE", (slug,)
        ).fetchone()
        if not row:
            return None
        try:
            sections = json.loads(row["sections"] or "[]")
        except json.JSONDecodeError:
            return None
        target = None
        for section in sections:
            if section.get("id") == section_id:
                section["clicks"] = int(section.get("clicks", 0)) + 1
                target = section
                break
        if target is None:
            return None
        conn.execute(
            "UPDATE pages SET sections = ? WHERE slug = ? COLLATE NOCASE",
            (json.dumps(sections), slug),
        )
        return target


# --------------------------------------------------------------------------- #
# AI usage accounting
# --------------------------------------------------------------------------- #
def ai_usage_count(user_id=None, since_seconds=None):
    query = "SELECT COUNT(*) AS c FROM ai_usage WHERE 1=1"
    params = []
    if user_id is not None:
        query += " AND user_id = ?"
        params.append(user_id)
    if since_seconds is not None:
        query += " AND created_at > ?"
        params.append(now() - since_seconds)
    with connect() as conn:
        return conn.execute(query, params).fetchone()["c"]


def record_ai_usage(user_id):
    with connect() as conn:
        conn.execute(
            "INSERT INTO ai_usage (user_id, created_at) VALUES (?, ?)", (user_id, now())
        )
