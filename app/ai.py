"""Gemini proxy for building link-in-bio pages.

The API key stays server-side; the browser never sees it. Output is constrained
with responseSchema so we always get valid, renderable page JSON.
"""

import json
import os
import random
import urllib.error
import urllib.request

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

THEMES = {
    "midnight": "near-black background, soft white text, mint accent",
    "sunset": "warm coral-to-amber gradient, cream text",
    "paper": "warm off-white background, ink-black text, minimal",
    "forest": "deep green background, sage accents",
    "candy": "playful pink/lilac gradient, bold rounded shapes",
    "mono": "high-contrast black and white, editorial serif",
}

SECTION_TYPES = ["link", "header", "text", "socials", "embed_video", "email_capture"]

# Constrained schema: Gemini returns exactly this shape.
PAGE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "display_name": {"type": "STRING"},
        "headline": {"type": "STRING"},
        "bio": {"type": "STRING"},
        "avatar": {"type": "STRING"},
        "theme": {"type": "STRING", "enum": list(THEMES.keys())},
        "sections": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "type": {"type": "STRING", "enum": SECTION_TYPES},
                    "title": {"type": "STRING"},
                    "body": {"type": "STRING"},
                    "url": {"type": "STRING"},
                },
                "required": ["type", "title"],
                "propertyOrdering": ["type", "title", "body", "url"],
            },
        },
    },
    "required": ["display_name", "headline", "bio", "avatar", "theme", "sections"],
    "propertyOrdering": ["display_name", "headline", "bio", "avatar", "theme", "sections"],
}

SYSTEM_PROMPT = """You are the design engine for Smint, a link-in-bio page builder.

You receive a description of a person, brand, or creator and return a complete,
tasteful link-in-bio page as JSON.

Rules:
- Write in the person's own voice, first person. No corporate filler.
- headline: max 60 characters. Punchy, specific. No hashtags.
- bio: max 200 characters. One or two sentences. No emoji spam.
- avatar: a SINGLE emoji that best represents them.
- theme: pick the one that best fits the vibe from the allowed list.
- sections: 3 to 7 items, ordered by importance. Use:
  - "link" for a destination (give a plausible url; prefer real domains like
    youtube.com, instagram.com, github.com, spotify.com, substack.com).
  - "socials" for a row of social icons (give urls comma-separated in url).
  - "text" for a short note or announcement (body holds the text).
  - "embed_video" only if video content is clearly core (url = a YouTube link).
  - "email_capture" if they sell, coach, or run a newsletter.
- Never invent credentials, prices, or claims they did not imply.
- Titles are short labels (max 32 chars), label-style, not sentences."""

DEMO_SLUGS = ["yourname"]


class GeminiError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def is_configured():
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def _post(url, payload, headers, timeout=45):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:600]
        if exc.code == 429:
            raise GeminiError(
                "The AI is busy right now (free-tier rate limit). Try again in a minute.",
                429,
            ) from exc
        if exc.code in (400, 403):
            raise GeminiError("The AI key was rejected. Check GEMINI_API_KEY.", 502) from exc
        raise GeminiError(f"AI request failed ({exc.code}): {body}", 502) from exc
    except urllib.error.URLError as exc:
        raise GeminiError("Could not reach the AI service. Check the server's network.", 504) from exc
    except TimeoutError as exc:
        raise GeminiError("The AI took too long to respond. Try again.", 504) from exc


def generate_page(prompt, current=None):
    """Ask Gemini for a full page. Falls back to a local generator without a key."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise GeminiError("Describe your page first.", 400)
    if len(prompt) > 1200:
        raise GeminiError("That description is too long (1200 characters max).", 400)

    if not is_configured():
        return demo_page(prompt), "demo"

    instruction = prompt
    if current:
        instruction += (
            "\n\nExisting page (improve/restyle it, keep what works):\n"
            + json.dumps(current)[:2000]
        )

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": instruction}]}],
        "generationConfig": {
            "temperature": 0.9,
            "maxOutputTokens": 1600,
            "responseMimeType": "application/json",
            "responseSchema": PAGE_SCHEMA,
        },
    }
    key = os.environ["GEMINI_API_KEY"].strip()
    url = f"{API_BASE}/{DEFAULT_MODEL}:generateContent"
    result = _post(
        url,
        payload,
        {"Content-Type": "application/json", "x-goog-api-key": key},
    )

    try:
        text = result["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        reason = ""
        try:
            reason = result["candidates"][0].get("finishReason", "")
        except (KeyError, IndexError, TypeError):
            pass
        if reason == "SAFETY":
            raise GeminiError("That prompt was blocked by the safety filter. Try rephrasing.", 400)
        raise GeminiError("The AI returned an empty response. Try again.", 502)

    try:
        page = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GeminiError("The AI returned malformed data. Try again.", 502) from exc

    return sanitize(page), "gemini"


# --------------------------------------------------------------------------- #
# validation / normalisation
# --------------------------------------------------------------------------- #
def _clean(text, limit):
    return str(text or "").strip().replace("\x00", "")[:limit]


def sanitize(page):
    """Never trust model output: coerce types, cap lengths, allowlist themes."""
    if not isinstance(page, dict):
        raise GeminiError("The AI returned an unexpected shape. Try again.", 502)

    theme = _clean(page.get("theme"), 24).lower()
    if theme not in THEMES:
        theme = "midnight"

    raw_sections = page.get("sections")
    if not isinstance(raw_sections, list):
        raw_sections = []

    sections, seen = [], 0
    for item in raw_sections[:8]:
        if not isinstance(item, dict):
            continue
        stype = _clean(item.get("type"), 24).lower()
        if stype not in SECTION_TYPES:
            stype = "link"
        title = _clean(item.get("title"), 60)
        url = _clean(item.get("url"), 500)
        if stype in ("link", "embed_video") and not url:
            continue
        if not title:
            continue
        section = {
            "id": f"s{seen + 1}",
            "type": stype,
            "title": title,
            "body": _clean(item.get("body"), 400),
            "url": url,
            "clicks": 0,
        }
        sections.append(section)
        seen += 1

    return {
        "display_name": _clean(page.get("display_name"), 40) or "Your name",
        "headline": _clean(page.get("headline"), 60),
        "bio": _clean(page.get("bio"), 200),
        "avatar": _clean(page.get("avatar"), 8) or "🙂",
        "theme": theme,
        "sections": sections,
    }


# --------------------------------------------------------------------------- #
# demo mode (no API key configured)
# --------------------------------------------------------------------------- #
DEMO_THEMES = list(THEMES.keys())


def demo_page(prompt):
    """Deterministic, prompt-aware page so the product works with no key."""
    text = prompt.lower()
    words = [w.strip(".,!?") for w in prompt.split() if len(w) > 2]
    name_guess = "Your name"
    ROLE_WORDS = {
        "a", "an", "the", "photographer", "designer", "developer", "engineer", "writer",
        "artist", "musician", "producer", "coach", "trainer", "student", "founder",
        "creator", "streamer", "teacher", "chef", "model", "filmmaker", "editor",
        "consultant", "freelancer", "illustrator", "architect", "just", "not", "also",
    }
    for marker in ("my name is ", "call me ", "i am ", "i'm ", "im "):
        if marker in text:
            tail = prompt[text.index(marker) + len(marker):]
            parts = [w.strip(" .,!;:") for w in tail.replace(",", " ").split()[:3]]
            picked = []
            for word in parts:
                if not word:
                    continue
                low = word.lower()
                if low in ROLE_WORDS or low in {"and", "who", "that", "but", "with"}:
                    break
                if not word[0].isalpha() or not word.isalpha():
                    break
                picked.append(word)
                if len(picked) == 2:
                    break
            if picked:
                name_guess = " ".join(picked).title()
            break
    if name_guess == "Your name" and words and words[0].lower() not in ROLE_WORDS:
        name_guess = words[0].title()

    theme = "midnight"
    for key, words_for in (
        ("sunset", ("warm", "travel", "photo", "food", "sun", "beach")),
        ("paper", ("writer", "minimal", "design", "editorial", "art")),
        ("forest", ("nature", "coach", "health", "yoga", "wellness")),
        ("candy", ("music", "fun", "playful", "stream", "gaming")),
        ("mono", ("developer", "engineer", "code", "tech", "portfolio")),
    ):
        if any(w in text for w in words_for):
            theme = key
            break

    avatar = "🙂"
    for emoji, keys in (
        ("🎨", ("design", "artist", "art")),
        ("💻", ("developer", "engineer", "code")),
        ("📷", ("photo", "photographer")),
        ("🎧", ("music", "dj", "producer")),
        ("✍️", ("writer", "author", "blog")),
        ("🏋️", ("fitness", "coach", "gym", "trainer")),
        ("🎮", ("gaming", "streamer")),
        ("🌱", ("nature", "garden", "sustainab")),
    ):
        if any(k in text for k in keys):
            avatar = emoji
            break

    sections = [
        {"id": "s1", "type": "link", "title": "Latest work",
         "body": "Fresh projects and case studies",
         "url": "https://example.com/work", "clicks": 0},
        {"id": "s2", "type": "socials", "title": "Find me online",
         "body": "",
         "url": "https://instagram.com/,https://x.com/,https://youtube.com/",
         "clicks": 0},
        {"id": "s3", "type": "text", "title": "About",
         "body": prompt.strip()[:200], "url": "", "clicks": 0},
        {"id": "s4", "type": "email_capture", "title": "Stay in the loop",
         "body": "Occasional notes, no spam.", "url": "", "clicks": 0},
    ]
    random.seed(len(prompt))
    return {
        "display_name": name_guess,
        "headline": f"{name_guess} — built from your description",
        "bio": ("Demo output. Add a GEMINI_API_KEY to your environment to get a "
                "page written properly for: " + prompt.strip()[:120]),
        "avatar": avatar,
        "theme": theme,
        "sections": sections,
    }
