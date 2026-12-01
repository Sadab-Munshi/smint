"""Server-rendered public link-in-bio page.

Rendered on the server so it loads fast, works without JS, and is indexable.
Themes are plain CSS variables so a new theme is a few lines of config.
"""

import html
import urllib.parse

THEMES = {
    "midnight": {"bg": "#07080c", "bg2": "#141a26", "fg": "#f2f5fb", "muted": "#9aa6bd",
                 "accent": "#7ff0c4", "card": "rgba(255,255,255,.055)",
                 "border": "rgba(255,255,255,.1)", "font": "sans", "radius": "16px"},
    "sunset": {"bg": "#26120c", "bg2": "#5d2c15", "fg": "#fff3e6", "muted": "#e0b894",
               "accent": "#ffb26b", "card": "rgba(255,255,255,.08)",
               "border": "rgba(255,255,255,.16)", "font": "sans", "radius": "18px"},
    "paper": {"bg": "#f4f1ea", "bg2": "#e8e2d6", "fg": "#1b1a17", "muted": "#6b665c",
              "accent": "#1b1a17", "card": "rgba(0,0,0,.035)",
              "border": "rgba(0,0,0,.12)", "font": "serif", "radius": "10px"},
    "forest": {"bg": "#08160f", "bg2": "#123024", "fg": "#eaf6ee", "muted": "#93b8a3",
               "accent": "#8fe0b0", "card": "rgba(255,255,255,.06)",
               "border": "rgba(255,255,255,.12)", "font": "sans", "radius": "16px"},
    "candy": {"bg": "#1c0f2e", "bg2": "#4a1d63", "fg": "#fdf4ff", "muted": "#d0aee6",
              "accent": "#ff9ee0", "card": "rgba(255,255,255,.1)",
              "border": "rgba(255,255,255,.2)", "font": "sans", "radius": "22px"},
    "mono": {"bg": "#ffffff", "bg2": "#f0f0f0", "fg": "#000000", "muted": "#666666",
             "accent": "#000000", "card": "rgba(0,0,0,.04)",
             "border": "rgba(0,0,0,.16)", "font": "serif", "radius": "2px"},
}

FONT_STACKS = {
    "sans": 'ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif',
    "serif": 'ui-serif,Georgia,"Times New Roman",Cambria,serif',
}


def esc(text):
    return html.escape(str(text or ""), quote=True)


def safe_url(url, base):
    """Only allow http(s); rewrite our own paths so links resolve on subdomains."""
    url = (url or "").strip()
    if not url:
        return ""
    low = url.lower()
    if low.startswith(("http://", "https://")):
        return url
    if low.startswith(("/", "#")):
        return base + url
    if low.startswith(("javascript:", "data:", "vbscript:")):
        return ""
    return "https://" + url


def _go(section_id, url, slug=""):
    """Build a same-origin click hop with the destination safely encoded."""
    hop = f"/go/{urllib.parse.quote(str(section_id), safe='')}?u=" + urllib.parse.quote(url, safe="")
    if slug:
        hop += "&p=" + urllib.parse.quote(str(slug), safe="")
    return hop


def _host_of(url):
    try:
        from urllib.parse import urlsplit
        host = urlsplit(url).netloc.lower().replace("www.", "")
        return host
    except Exception:
        return ""


SOCIAL_ICONS = {
    "instagram.com": ("Instagram", "M12 2.2c3.2 0 3.6 0 4.9.07 1.2.06 1.8.25 2.2.42.6.23 1 .5 1.4.94.44.44.71.84.94 1.4.17.4.36 1 .42 2.2.06 1.3.07 1.7.07 4.9s0 3.6-.07 4.9c-.06 1.2-.25 1.8-.42 2.2a3.8 3.8 0 0 1-.94 1.4 3.8 3.8 0 0 1-1.4.94c-.4.17-1 .36-2.2.42-1.3.06-1.7.07-4.9.07s-3.6 0-4.9-.07c-1.2-.06-1.8-.25-2.2-.42a3.8 3.8 0 0 1-1.4-.94 3.8 3.8 0 0 1-.94-1.4c-.17-.4-.36-1-.42-2.2C2.2 15.6 2.2 15.2 2.2 12s0-3.6.07-4.9c.06-1.2.25-1.8.42-2.2.23-.6.5-1 .94-1.4.44-.44.84-.71 1.4-.94.4-.17 1-.36 2.2-.42C8.4 2.2 8.8 2.2 12 2.2Zm0 3.4a6.4 6.4 0 1 0 0 12.8 6.4 6.4 0 0 0 0-12.8Zm0 2.25a4.15 4.15 0 1 1 0 8.3 4.15 4.15 0 0 1 0-8.3Zm6.6-2.6a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z"),
    "x.com": ("X", "M18.9 2H22l-7 8 8.2 12h-6.4l-5-7.3L6 22H2.9l7.5-8.6L2 2h6.6l4.5 6.6L18.9 2Z"),
    "twitter.com": ("X", "M18.9 2H22l-7 8 8.2 12h-6.4l-5-7.3L6 22H2.9l7.5-8.6L2 2h6.6l4.5 6.6L18.9 2Z"),
    "youtube.com": ("YouTube", "M21.6 7.2a2.8 2.8 0 0 0-2-2C17.9 4.8 12 4.8 12 4.8s-5.9 0-7.6.4a2.8 2.8 0 0 0-2 2C2 8.9 2 12 2 12s0 3.1.4 4.8a2.8 2.8 0 0 0 2 2c1.7.4 7.6.4 7.6.4s5.9 0 7.6-.4a2.8 2.8 0 0 0 2-2C22 15.1 22 12 22 12s0-3.1-.4-4.8ZM10 15.5v-7l6 3.5-6 3.5Z"),
    "github.com": ("GitHub", "M12 2a10 10 0 0 0-3.2 19.5c.5.1.7-.2.7-.5v-1.8c-2.8.6-3.4-1.3-3.4-1.3-.5-1.2-1.1-1.5-1.1-1.5-.9-.6.1-.6.1-.6 1 .1 1.5 1 1.5 1 .9 1.5 2.3 1.1 2.9.8.1-.6.3-1.1.6-1.3-2.2-.3-4.6-1.1-4.6-5 0-1.1.4-2 1-2.7-.1-.3-.4-1.3.1-2.7 0 0 .8-.3 2.7 1a9.4 9.4 0 0 1 5 0c1.9-1.3 2.7-1 2.7-1 .5 1.4.2 2.4.1 2.7.6.7 1 1.6 1 2.7 0 3.9-2.4 4.7-4.6 5 .4.3.7.9.7 1.9v2.8c0 .3.2.6.7.5A10 10 0 0 0 12 2Z"),
    "linkedin.com": ("LinkedIn", "M4.98 3.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5ZM3 9h4v12H3V9Zm7 0h3.8v1.7h.05c.53-1 1.8-2 3.7-2 4 0 4.7 2.5 4.7 5.8V21h-4v-5.6c0-1.4 0-3.2-2-3.2s-2.2 1.5-2.2 3.1V21H10V9Z"),
    "tiktok.com": ("TikTok", "M16.5 2h-3v13.2a2.6 2.6 0 1 1-2.6-2.6c.3 0 .5 0 .8.1V9.6a5.7 5.7 0 1 0 4.8 5.6V8.6c1 .7 2.2 1.1 3.5 1.1V6.6a3.9 3.9 0 0 1-3.5-3.6V2Z"),
    "spotify.com": ("Spotify", "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.6 14.4a.8.8 0 0 1-1.1.3c-3-1.8-6.7-2.2-11-1.2a.8.8 0 1 1-.3-1.5c4.6-1 8.7-.6 12 1.3.4.2.5.7.4 1.1Zm1.2-2.7a1 1 0 0 1-1.3.3c-3.4-2-8.5-2.6-12.4-1.4a1 1 0 1 1-.6-1.9c4.5-1.4 10.1-.7 14 1.6.4.3.6.9.3 1.4Zm.1-2.8C14.4 8.6 8.5 8.4 5.2 9.4a1.2 1.2 0 1 1-.7-2.3c3.9-1.2 10.4-.9 14.5 1.5a1.2 1.2 0 0 1-1.2 2.1Z"),
    "substack.com": ("Substack", "M3 3h18v3H3V3Zm0 5.5h18v3H3v-3ZM3 14h18v7l-9-4.2L3 21v-7Z"),
    "medium.com": ("Medium", "M2 6h1.9l5.4 9.8V6H13v12h-1.9L5.7 8.2V18H2V6Zm13.9 0h3.6l1.6 6.3L22.7 6H24v12h-2.6V9.9l-1.9 7.4h-1.4l-1.9-7.4V18H15.9V6Z"),
    "behance.net": ("Behance", "M2 4h7.6c2.6 0 4.2 1.2 4.2 3.4 0 1.4-.7 2.4-1.9 2.9 1.6.4 2.5 1.6 2.5 3.3 0 2.5-1.8 3.9-4.7 3.9H2V4Zm3.2 5.3h3.5c1.1 0 1.7-.5 1.7-1.4 0-.9-.6-1.4-1.7-1.4H5.2v2.8Zm0 5.9h3.9c1.3 0 2-.6 2-1.6s-.7-1.6-2-1.6H5.2v3.2ZM16 8h6v1.9h-6V8Zm3 2.6c2.6 0 4.3 1.8 4.3 4.6v.6h-6.4c.2 1.2 1 1.9 2.2 1.9.9 0 1.6-.4 1.9-1.1h2.2c-.5 1.9-2 3-4.1 3-2.7 0-4.5-1.9-4.5-4.5s1.8-4.5 4.4-4.5Zm-2.1 3.6h4.1c-.2-1.1-.9-1.7-2-1.7s-1.9.6-2.1 1.7Z"),
    "dribbble.com": ("Dribbble", "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm6.6 4.6a8.3 8.3 0 0 1 1.9 5.2c-.3-.1-3.2-.7-6.1-.3l-.3-.7c3.1-1.3 4.3-3.2 4.5-4.2ZM12 3.7c2 0 3.8.7 5.2 1.9-.2.8-1.2 2.6-4.2 3.8A41 41 0 0 0 9.7 4c.7-.2 1.5-.3 2.3-.3ZM7.9 4.6a47 47 0 0 1 3.3 5.2c-3.9 1-7.2 1-7.6 1a8.4 8.4 0 0 1 4.3-6.2ZM3.7 12v-.3c.4 0 4.3.1 8.5-1.2l.4.7c-4.4 1.2-6.6 4.6-6.8 5A8.3 8.3 0 0 1 3.7 12Zm8.3 8.3a8.3 8.3 0 0 1-5.1-1.7c.2-.3 1.8-3.4 6.6-5 1.4 3.6 1.9 6.5 2 7.3-.9.4-2.2.6-3.5.4Zm4.4-1.5c-.1-.7-.6-3.4-1.9-6.9 2.8-.4 5.2.3 5.5.4a8.3 8.3 0 0 1-3.6 6.5Z"),
}


def social_icon(url):
    host = _host_of(url)
    for domain, (name, path) in SOCIAL_ICONS.items():
        if host.endswith(domain):
            return name, path
    return None, None


def render_page(page, base_domain, is_preview=False, base_url=None, canonical=None):
    """Return a complete HTML document for a page dict."""
    theme_key = page.get("theme") if page.get("theme") in THEMES else "midnight"
    t = THEMES[theme_key]
    font = FONT_STACKS.get(t["font"], FONT_STACKS["sans"])
    slug = page.get("slug", "")
    name = page.get("display_name") or slug
    headline = page.get("headline") or ""
    bio = page.get("bio") or ""
    avatar = page.get("avatar") or "🙂"
    sections = page.get("sections") or []
    base = (base_url or f"https://{base_domain}").rstrip("/")

    cards = []
    for section in sections:
        stype = section.get("type", "link")
        sid = esc(section.get("id", ""))
        title = esc(section.get("title", ""))
        body = esc(section.get("body", ""))

        if stype == "socials":
            urls = [u.strip() for u in (section.get("url") or "").split(",") if u.strip()]
            icons = []
            for raw in urls[:8]:
                url = safe_url(raw, base)
                if not url:
                    continue
                label, path = social_icon(url)
                if not path:
                    continue
                icons.append(
                    f'<a class="social" href="{_go(sid, url, slug)}" target="_blank" '
                    f'rel="noopener nofollow" aria-label="{esc(label)}" title="{esc(label)}">'
                    f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{path}"/></svg></a>'
                )
            if icons:
                cards.append(
                    f'<div class="socials">{ "".join(icons) }</div>'
                )
            continue

        if stype == "header":
            cards.append(f'<h2 class="section-header">{title}</h2>')
            continue

        if stype == "text":
            cards.append(
                f'<div class="card plain">'
                f'<div class="card-title">{title}</div>'
                f'<p class="card-body">{body}</p></div>'
            )
            continue

        if stype == "embed_video":
            url = safe_url(section.get("url"), base)
            video_id = ""
            if "youtube.com/watch?v=" in url:
                video_id = url.split("v=")[1].split("&")[0][:20]
            elif "youtu.be/" in url:
                video_id = url.rsplit("youtu.be/", 1)[1].split("?")[0][:20]
            if video_id:
                cards.append(
                    f'<div class="card video"><div class="card-title">{title}</div>'
                    f'<div class="ratio"><iframe src="https://www.youtube-nocookie.com/embed/{esc(video_id)}" '
                    f'title="{title}" loading="lazy" allowfullscreen '
                    f'referrerpolicy="strict-origin-when-cross-origin"></iframe></div></div>'
                )
            continue

        if stype == "email_capture":
            cards.append(
                f'<form class="card signup" method="post" action="/api/subscribe">'
                f'<div class="card-title">{title}</div>'
                f'<p class="card-body">{body}</p>'
                f'<input type="hidden" name="slug" value="{esc(slug)}">'
                f'<div class="signup-row">'
                f'<input type="email" name="email" placeholder="you@email.com" required '
                f'aria-label="Email address">'
                f'<button type="submit">Join</button></div>'
                f'<div class="form-note" data-note></div></form>'
            )
            continue

        url = safe_url(section.get("url"), base)
        if not url:
            continue
        cards.append(
            f'<a class="card" href="{_go(sid, url, slug)}" target="_blank" '
            f'rel="noopener nofollow" data-track="{sid}">'
            f'<span><span class="card-title">{title}</span>'
            + (f'<span class="card-sub">{body}</span>' if body else "")
            + '</span><span class="chev" aria-hidden="true">→</span></a>'
        )

    if not canonical:
        canonical = f"{base}/{slug}" if slug else base
    meta_desc = esc(bio or f"{name} on Smint")[:180]
    initials = esc((name or "?")[:1].upper())

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{esc(name)} · links</title>
<meta name="description" content="{meta_desc}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="profile">
<meta property="og:title" content="{esc(name)}">
<meta property="og:description" content="{meta_desc}">
<meta property="og:url" content="{esc(canonical)}">
<meta name="twitter:card" content="summary">
<meta name="theme-color" content="{t['bg']}">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>{esc(avatar[:2])}</text></svg>">
<style>
  :root{{color-scheme:{'light' if theme_key in ('paper','mono') else 'dark'}}}
  *{{box-sizing:border-box}}
  html,body{{margin:0;min-height:100%}}
  body{{font-family:{font},"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji";background:{t['bg']};color:{t['fg']};
    background-image:radial-gradient(120% 60% at 50% -10%,{t['bg2']} 0%,{t['bg']} 62%);
    background-attachment:fixed;-webkit-font-smoothing:antialiased;line-height:1.5;
    display:flex;flex-direction:column;align-items:center;padding:44px 20px 56px}}
  .wrap{{width:100%;max-width:460px}}
  header{{text-align:center;margin-bottom:26px}}
  .avatar{{font-family:"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif;
    width:88px;height:88px;border-radius:50%;margin:0 auto 16px;display:grid;place-items:center;
    font-size:42px;background:{t['card']};border:1px solid {t['border']};
    box-shadow:0 12px 34px rgba(0,0,0,.28)}}
  h1{{margin:0 0 7px;font-size:25px;letter-spacing:-.025em;font-weight:780}}
  .headline{{margin:0 0 10px;font-size:15px;color:{t['accent']};font-weight:600}}
  .bio{{margin:0;color:{t['muted']};font-size:14.5px;line-height:1.62;white-space:pre-wrap}}
  .cards{{display:flex;flex-direction:column;gap:11px;margin-top:28px}}
  .card{{display:flex;align-items:center;justify-content:space-between;gap:14px;
    width:100%;padding:15px 18px;border-radius:{t['radius']};background:{t['card']};
    border:1px solid {t['border']};color:inherit;text-decoration:none;
    transition:transform .16s ease,box-shadow .16s ease,border-color .16s ease;
    font-family:inherit;text-align:left;cursor:pointer}}
  .card:hover{{transform:translateY(-2px);border-color:{t['accent']};
    box-shadow:0 14px 30px rgba(0,0,0,.26)}}
  .card:active{{transform:translateY(0)}}
  .card-title{{display:block;font-weight:680;font-size:15.5px;letter-spacing:-.01em}}
  .card-sub{{display:block;font-size:12.5px;color:{t['muted']};margin-top:3px}}
  .chev{{color:{t['muted']};font-size:16px;flex:none}}
  .card.plain{{display:block;cursor:default}}
  .card.plain:hover{{transform:none;box-shadow:none;border-color:{t['border']}}}
  .card-body{{margin:7px 0 0;font-size:14px;color:{t['muted']};white-space:pre-wrap}}
  .section-header{{margin:12px 0 -2px;font-size:12px;text-transform:uppercase;
    letter-spacing:.12em;color:{t['muted']};font-weight:750}}
  .socials{{display:flex;flex-wrap:wrap;gap:12px;justify-content:center;padding:6px 0}}
  .social{{width:46px;height:46px;border-radius:50%;display:grid;place-items:center;
    background:{t['card']};border:1px solid {t['border']};transition:transform .16s ease,border-color .16s}}
  .social:hover{{transform:translateY(-2px);border-color:{t['accent']}}}
  .social svg{{width:21px;height:21px;fill:{t['fg']}}}
  .card.video{{display:block}}
  .ratio{{position:relative;padding-top:56.25%;margin-top:11px;border-radius:10px;overflow:hidden}}
  .ratio iframe{{position:absolute;inset:0;width:100%;height:100%;border:0}}
  .card.signup{{display:block}}
  .signup-row{{display:flex;gap:8px;margin-top:11px}}
  .signup-row input{{flex:1;min-width:0;padding:11px 13px;border-radius:10px;
    border:1px solid {t['border']};background:{t['card']};color:{t['fg']};
    font-family:inherit;font-size:14px;outline:none}}
  .signup-row input:focus{{border-color:{t['accent']}}}
  .signup-row button{{padding:11px 18px;border-radius:10px;border:0;cursor:pointer;
    font-family:inherit;font-weight:700;font-size:14px;background:{t['accent']};
    color:{t['bg']}}}
  .form-note{{font-size:12.5px;color:{t['muted']};margin-top:8px;min-height:1.2em}}
  footer{{margin-top:40px;text-align:center;font-size:11.5px;color:{t['muted']};opacity:.8}}
  footer a{{color:inherit;text-decoration:none;border-bottom:1px solid currentColor}}
  .preview-flag{{position:fixed;top:0;left:0;right:0;background:#f5c542;color:#141000;
    font-size:12px;font-weight:700;text-align:center;padding:6px;letter-spacing:.04em;z-index:9}}
  @media (prefers-reduced-motion:reduce){{*{{transition:none!important}}}}
  @media (max-width:420px){{
    body{{padding:32px 16px 44px}}
    .avatar{{width:76px;height:76px;font-size:36px}}
    h1{{font-size:22px}}
  }}
</style>
</head>
<body>
{'<div class="preview-flag">PREVIEW — not visible to visitors yet</div>' if is_preview else ''}
<div class="wrap">
  <header>
    <div class="avatar" aria-hidden="true">{esc(avatar)}</div>
    <h1>{esc(name)}</h1>
    {f'<p class="headline">{esc(headline)}</p>' if headline else ''}
    {f'<p class="bio">{esc(bio)}</p>' if bio else ''}
  </header>
  <div class="cards">
    {''.join(cards)}
  </div>
  <footer>Powered by <a href="{esc(base)}" rel="noopener">Smint</a></footer>
</div>
<script>
document.querySelectorAll('form.signup').forEach(function (form) {{
  form.addEventListener('submit', async function (ev) {{
    ev.preventDefault();
    var note = form.querySelector('[data-note]');
    var data = new FormData(form);
    note.textContent = 'Joining…';
    try {{
      var res = await fetch('/api/subscribe', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ slug: data.get('slug'), email: data.get('email') }})
      }});
      var out = await res.json();
      note.textContent = res.ok ? 'You are on the list ✓' : (out.error || 'Something went wrong');
      if (res.ok) form.querySelector('input[type=email]').value = '';
    }} catch (err) {{
      note.textContent = 'Network error — try again';
    }}
  }});
}});
</script>
</body>
</html>"""


def render_error(status, title, message, base=f"https://sm.int.yt"):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · Smint</title>
<style>
:root{{color-scheme:dark}}
body{{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;
font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
background:radial-gradient(1200px 600px at 50% -10%,#1b2333 0%,#07080c 60%);color:#eef2f9}}
.card{{max-width:440px;text-align:center;background:rgba(255,255,255,.045);
border:1px solid rgba(255,255,255,.1);border-radius:24px;padding:42px 34px;
box-shadow:0 30px 80px rgba(0,0,0,.55)}}
h1{{margin:0 0 10px;font-size:24px;letter-spacing:-.02em}}
p{{margin:0 0 6px;color:#9aa6bd;line-height:1.6;font-size:14.5px}}
code{{background:rgba(255,255,255,.08);padding:3px 8px;border-radius:7px;font-size:13.5px}}
a.btn{{display:inline-block;margin-top:22px;padding:12px 24px;border-radius:12px;
font-weight:660;text-decoration:none;color:#06121a;
background:linear-gradient(135deg,#7ff0c4,#63d2ff)}}
</style></head><body><div class="card">
<h1>{esc(title)}</h1>
<p>{message}</p>
<a class="btn" href="{esc(base)}">Claim this name</a>
</div></body></html>"""
