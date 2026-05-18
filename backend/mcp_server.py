"""
mcp_server.py — FastMCP server for GitHub Dev Card Generator.

Tools
-----
1. scrape_github       — fetch public GitHub profile + repo data
2. analyze_profile     — run Gemini 2.5 Flash personality analysis
3. generate_card_html  — render a self-contained themed HTML dev card
4. save_card           — persist the HTML and return its URL path

Run:
    uv run python mcp_server.py
"""

from __future__ import annotations

import json
import os
import pathlib
import textwrap
from collections import defaultdict

import httpx
from dotenv import load_dotenv
from fastmcp import FastMCP
from google import genai
from google.genai import types as genai_types

load_dotenv()

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

GITHUB_API = "https://api.github.com"
STATIC_DIR = pathlib.Path(__file__).parent / "static" / "cards"
GEMINI_MODEL = "gemini-2.5-flash"

# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------

mcp = FastMCP(
    name="github-card-tools",
)

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _gh_headers() -> dict:
    token = os.getenv("GITHUB_TOKEN", "")
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _gemini_client() -> genai.Client:
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY environment variable is not set.")
    return genai.Client(api_key=api_key)


# Theme registry used by generate_card_html
_THEMES: dict[str, dict] = {
    "hacker": {
        "bg": "#0d1117",
        "surface": "#161b22",
        "border": "#30363d",
        "accent": "#39d353",
        "accent2": "#58a6ff",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "badge_bg": "#1b2a1b",
        "badge_fg": "#39d353",
        "gradient": "linear-gradient(135deg,#0d1117 0%,#0a1f0a 100%)",
        "glow": "rgba(57,211,83,.18)",
        "emoji": "💀",
    },
    "builder": {
        "bg": "#f0f4ff",
        "surface": "#ffffff",
        "border": "#d0d7de",
        "accent": "#0550ae",
        "accent2": "#cf222e",
        "text": "#1f2328",
        "muted": "#57606a",
        "badge_bg": "#ddf4ff",
        "badge_fg": "#0550ae",
        "gradient": "linear-gradient(135deg,#e8f0fe 0%,#fce8e6 100%)",
        "glow": "rgba(5,80,174,.12)",
        "emoji": "🏗️",
    },
    "researcher": {
        "bg": "#1a1a2e",
        "surface": "#16213e",
        "border": "#0f3460",
        "accent": "#e94560",
        "accent2": "#a8dadc",
        "text": "#eaeaea",
        "muted": "#a8b2d8",
        "badge_bg": "#0f3460",
        "badge_fg": "#a8dadc",
        "gradient": "linear-gradient(135deg,#1a1a2e 0%,#16213e 100%)",
        "glow": "rgba(233,69,96,.18)",
        "emoji": "🔬",
    },
    "designer": {
        "bg": "#fffbf7",
        "surface": "#ffffff",
        "border": "#f0d9c8",
        "accent": "#ff6b6b",
        "accent2": "#feca57",
        "text": "#2d3436",
        "muted": "#636e72",
        "badge_bg": "#fff0f0",
        "badge_fg": "#ff6b6b",
        "gradient": "linear-gradient(135deg,#fff5f5 0%,#fffbe6 100%)",
        "glow": "rgba(255,107,107,.15)",
        "emoji": "🎨",
    },
    "open-source-hero": {
        "bg": "#0f0c29",
        "surface": "#1a1440",
        "border": "#302b63",
        "accent": "#f7971e",
        "accent2": "#ffd200",
        "text": "#f0e6ff",
        "muted": "#b39ddb",
        "badge_bg": "#2d1b69",
        "badge_fg": "#ffd200",
        "gradient": "linear-gradient(135deg,#0f0c29 0%,#302b63 50%,#24243e 100%)",
        "glow": "rgba(247,151,30,.2)",
        "emoji": "🦸",
    },
    "data-wizard": {
        "bg": "#071017",
        "surface": "#0e1f2b",
        "border": "#1a3a4a",
        "accent": "#00d4ff",
        "accent2": "#7c3aed",
        "text": "#e2f8ff",
        "muted": "#7ab8cc",
        "badge_bg": "#0a2a38",
        "badge_fg": "#00d4ff",
        "gradient": "linear-gradient(135deg,#071017 0%,#0e1f2b 100%)",
        "glow": "rgba(0,212,255,.18)",
        "emoji": "🧙",
    },
    "cloud-native": {
        "bg": "#e8f4f8",
        "surface": "#ffffff",
        "border": "#b3d9ec",
        "accent": "#0288d1",
        "accent2": "#26a69a",
        "text": "#0d2b3e",
        "muted": "#456b7a",
        "badge_bg": "#e0f7fa",
        "badge_fg": "#0288d1",
        "gradient": "linear-gradient(135deg,#e3f2fd 0%,#e0f7fa 100%)",
        "glow": "rgba(2,136,209,.14)",
        "emoji": "☁️",
    },
}

_DEFAULT_THEME = _THEMES["hacker"]


# ---------------------------------------------------------------------------
# Tool 1 — scrape_github
# ---------------------------------------------------------------------------

@mcp.tool()
async def scrape_github(username: str) -> dict:
    """
    Fetch a GitHub user's public profile and top repository data.

    Args:
        username: GitHub username (e.g. 'torvalds').

    Returns:
        dict with keys: username, name, bio, location, avatar_url,
        public_repos, followers, following, member_since, top_repos (list[6]),
        top_languages (list of {language, bytes}).
    """
    headers = _gh_headers()

    async with httpx.AsyncClient(timeout=15) as client:
        # --- profile ---
        profile_resp = await client.get(f"{GITHUB_API}/users/{username}", headers=headers)
        profile_resp.raise_for_status()
        profile = profile_resp.json()

        # --- repositories (sort by stars, grab top 6) ---
        repos_resp = await client.get(
            f"{GITHUB_API}/users/{username}/repos",
            headers=headers,
            params={"sort": "stargazers_count", "direction": "desc", "per_page": 30},
        )
        repos_resp.raise_for_status()
        all_repos = repos_resp.json()

        top_repos = [
            {
                "name": r["name"],
                "description": r.get("description") or "",
                "stars": r.get("stargazers_count", 0),
                "forks": r.get("forks_count", 0),
                "language": r.get("language") or "Unknown",
                "url": r["html_url"],
                "topics": r.get("topics", []),
            }
            for r in all_repos
            if not r.get("fork")  # skip forks for top-repos
        ][:6]

        # --- aggregate languages across all non-fork repos ---
        lang_totals: dict[str, int] = defaultdict(int)
        for repo in all_repos:
            if repo.get("fork") or not repo.get("language"):
                continue
            lang_resp = await client.get(
                f"{GITHUB_API}/repos/{username}/{repo['name']}/languages",
                headers=headers,
            )
            if lang_resp.status_code == 200:
                for lang, byte_count in lang_resp.json().items():
                    lang_totals[lang] += byte_count

    top_languages = [
        {"language": lang, "bytes": count}
        for lang, count in sorted(lang_totals.items(), key=lambda x: x[1], reverse=True)
    ][:8]

    member_since = profile.get("created_at", "")[:4]  # just the year

    return {
        "username": profile.get("login"),
        "name": profile.get("name") or profile.get("login"),
        "bio": profile.get("bio") or "",
        "location": profile.get("location") or "",
        "avatar_url": profile.get("avatar_url", ""),
        "blog": profile.get("blog") or "",
        "twitter_username": profile.get("twitter_username") or "",
        "company": profile.get("company") or "",
        "public_repos": profile.get("public_repos", 0),
        "followers": profile.get("followers", 0),
        "following": profile.get("following", 0),
        "member_since": member_since,
        "top_repos": top_repos,
        "top_languages": top_languages,
    }


# ---------------------------------------------------------------------------
# Tool 2 — analyze_profile
# ---------------------------------------------------------------------------

@mcp.tool()
async def analyze_profile(github_data: dict) -> dict:
    """
    Use Gemini 2.5 Flash to infer a developer personality from GitHub data.

    Args:
        github_data: The dict returned by scrape_github.

    Returns:
        dict with keys: developer_vibe (str), top_skills (list[str]),
        fun_fact (str), card_theme (str).
    """
    client = _gemini_client()

    # Build a concise context summary for the model
    lang_names = [l["language"] for l in github_data.get("top_languages", [])][:5]
    repo_names = [r["name"] for r in github_data.get("top_repos", [])]

    prompt = textwrap.dedent(f"""
        You are a witty developer-personality analyst.

        Analyse this GitHub developer profile and return ONLY a valid JSON object —
        no markdown, no code fences, no prose outside the JSON.

        Profile data:
        - Name:          {github_data.get('name')}
        - Bio:           {github_data.get('bio') or 'N/A'}
        - Location:      {github_data.get('location') or 'Unknown'}
        - Public repos:  {github_data.get('public_repos')}
        - Followers:     {github_data.get('followers')}
        - Top languages: {', '.join(lang_names) or 'N/A'}
        - Top repos:     {', '.join(repo_names) or 'N/A'}
        - Member since:  {github_data.get('member_since')}

        Return exactly this JSON schema (all fields required):
        {{
          "developer_vibe": "<one punchy sentence that captures their coding personality>",
          "top_skills":     ["<skill 1>", "<skill 2>", "<skill 3>"],
          "fun_fact":       "<one clever insight inferred from their repos / languages>",
          "card_theme":     "<exactly one of: hacker | builder | researcher | designer | open-source-hero | data-wizard | cloud-native>"
        }}

        Rules:
        - developer_vibe must be colourful, specific, and ≤ 15 words.
        - top_skills should be concrete tech skills, not generic adjectives.
        - fun_fact must reference something specific from their repo names or language choices.
        - card_theme must be exactly one of the listed options — pick the best fit.
        - Return ONLY the JSON object.
    """).strip()

    from pydantic import BaseModel
    class ProfileAnalysis(BaseModel):
        developer_vibe: str
        top_skills: list[str]
        fun_fact: str
        card_theme: str

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=genai_types.GenerateContentConfig(
            temperature=0.9,
            response_mime_type="application/json",
            response_schema=ProfileAnalysis,
        ),
    )

    raw = response.text.strip()

    # Strip accidental markdown fences if the model adds them
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    try:
        analysis = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Gemini returned invalid JSON:\n{raw}") from exc

    # Validate theme key; fall back to hacker
    valid_themes = set(_THEMES.keys())
    if analysis.get("card_theme") not in valid_themes:
        analysis["card_theme"] = "hacker"

    return analysis


# ---------------------------------------------------------------------------
# Tool 3 — generate_card_html
# ---------------------------------------------------------------------------

@mcp.tool()
async def generate_card_html(username: str, github_data: dict, analysis: dict) -> str:
    """
    Render a self-contained, themed HTML dev card string.

    Args:
        username:    GitHub username.
        github_data: Output of scrape_github.
        analysis:    Output of analyze_profile.

    Returns:
        A complete HTML document string (no external dependencies).
    """
    theme_key = analysis.get("card_theme", "hacker")
    t = _THEMES.get(theme_key, _DEFAULT_THEME)

    # ── Data prep ────────────────────────────────────────────────────────────
    name        = github_data.get("name") or username
    bio         = github_data.get("bio") or ""
    location    = github_data.get("location") or ""
    avatar_url  = github_data.get("avatar_url", "")
    public_repos= github_data.get("public_repos", 0)
    followers   = github_data.get("followers", 0)
    member_since= github_data.get("member_since", "")
    top_repos   = github_data.get("top_repos", [])[:3]
    top_langs   = github_data.get("top_languages", [])[:5]

    vibe        = analysis.get("developer_vibe", "")
    skills      = analysis.get("top_skills", [])
    fun_fact    = analysis.get("fun_fact", "")
    emoji       = t["emoji"]

    # ── Sub-components ────────────────────────────────────────────────────────
    def skill_badges(skills_list: list[str]) -> str:
        return "".join(
            f'<span class="badge">{s}</span>' for s in skills_list
        )

    def repo_cards(repos: list[dict]) -> str:
        rows = []
        for r in repos:
            rows.append(f"""
            <a class="repo" href="{r['url']}" target="_blank" rel="noopener">
              <div class="repo-name">📦 {r['name']}</div>
              <div class="repo-desc">{r['description'][:80] + '…' if len(r['description']) > 80 else r['description']}</div>
              <div class="repo-meta">
                <span>⭐ {_fmt(r['stars'])}</span>
                <span>🍴 {_fmt(r['forks'])}</span>
                {'<span>● ' + r['language'] + '</span>' if r['language'] != 'Unknown' else ''}
              </div>
            </a>""")
        return "\n".join(rows)

    def lang_bar(langs: list[dict]) -> str:
        if not langs:
            return ""
        total = sum(l["bytes"] for l in langs) or 1
        _LANG_COLORS = ["#3572A5","#f1e05a","#e34c26","#bc8cff","#3fb950",
                        "#ffa657","#00ADD8","#f85149"]
        segs = "".join(
            f'<div class="ls" style="flex:{l["bytes"]/total*100:.1f};'
            f'background:{_LANG_COLORS[i % len(_LANG_COLORS)]}" '
            f'title="{l["language"]}"></div>'
            for i, l in enumerate(langs)
        )
        legend = "".join(
            f'<span class="ll"><span class="ld" style="background:{_LANG_COLORS[i % len(_LANG_COLORS)]}"></span>{l["language"]}</span>'
            for i, l in enumerate(langs)
        )
        return f'<div class="lang-track">{segs}</div><div class="lang-legend">{legend}</div>'

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{name} — GitHub Dev Card</title>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet"/>
<style>
  *,*::before,*::after{{box-sizing:border-box;margin:0;padding:0}}
  body{{
    font-family:'Inter',system-ui,sans-serif;
    background:{t['gradient']};
    min-height:100vh;
    display:flex;align-items:center;justify-content:center;
    padding:2rem 1rem;
  }}
  .card{{
    width:100%;max-width:500px;
    background:{t['surface']};
    border:1px solid {t['border']};
    border-radius:20px;
    overflow:hidden;
    box-shadow:0 0 60px {t['glow']},0 20px 60px rgba(0,0,0,.4);
  }}

  /* Banner */
  .banner{{
    height:100px;
    background:{t['gradient']};
    position:relative;
    display:flex;align-items:flex-end;justify-content:flex-end;
    padding:.75rem 1.25rem;
  }}
  .banner::after{{
    content:'';position:absolute;inset:0;
    background:radial-gradient(ellipse at 20% 50%,{t['glow']},transparent 60%);
  }}
  .theme-badge{{
    font-size:1.8rem;
    position:relative;z-index:1;
    filter:drop-shadow(0 2px 8px {t['glow']});
  }}

  /* Avatar */
  .avatar-wrap{{
    margin:-44px 0 0 24px;
    position:relative;z-index:2;
  }}
  .avatar{{
    width:88px;height:88px;border-radius:50%;
    border:3px solid {t['surface']};
    object-fit:cover;display:block;
    box-shadow:0 0 20px {t['glow']};
  }}

  /* Body */
  .body{{padding:.85rem 1.5rem 1.5rem}}
  .name{{font-size:1.35rem;font-weight:800;color:{t['text']};margin-top:.35rem}}
  .handle{{font-family:'JetBrains Mono',monospace;font-size:.82rem;color:{t['muted']};margin-top:.1rem}}
  .vibe{{
    font-size:.9rem;color:{t['accent']};font-weight:600;
    margin-top:.65rem;line-height:1.5;
    text-shadow:0 0 12px {t['glow']};
  }}
  .bio{{font-size:.84rem;color:{t['muted']};margin-top:.45rem;line-height:1.55}}

  /* Badges */
  .badges{{display:flex;flex-wrap:wrap;gap:.4rem;margin-top:.85rem}}
  .badge{{
    background:{t['badge_bg']};color:{t['badge_fg']};
    border:1px solid {t['accent']}44;
    border-radius:99px;font-size:.75rem;font-weight:600;
    padding:.25rem .75rem;
    transition:transform .15s;
  }}
  .badge:hover{{transform:scale(1.07)}}

  /* Fun fact */
  .fun-fact{{
    background:{t['badge_bg']};
    border-left:3px solid {t['accent']};
    border-radius:0 8px 8px 0;
    color:{t['text']};font-size:.82rem;line-height:1.55;
    margin-top:1rem;padding:.65rem .85rem;
  }}
  .fun-fact::before{{content:'💡 ';}}

  /* Stats */
  .stats{{display:grid;grid-template-columns:repeat(3,1fr);gap:.6rem;margin-top:1rem}}
  .stat{{
    background:{t['bg']};border:1px solid {t['border']};
    border-radius:10px;padding:.65rem .5rem;text-align:center;
  }}
  .stat-val{{font-size:1.3rem;font-weight:800;color:{t['accent']}}}
  .stat-lbl{{font-size:.7rem;color:{t['muted']};text-transform:uppercase;letter-spacing:.06em;margin-top:.15rem}}

  /* Languages */
  .section-title{{font-size:.72rem;font-weight:700;color:{t['muted']};text-transform:uppercase;letter-spacing:.1em;margin:1.1rem 0 .55rem}}
  .lang-track{{display:flex;height:8px;border-radius:99px;overflow:hidden;gap:2px}}
  .ls{{height:100%}}
  .lang-legend{{display:flex;flex-wrap:wrap;gap:.3rem .7rem;margin-top:.5rem}}
  .ll{{display:flex;align-items:center;gap:.3rem;font-size:.75rem;color:{t['muted']}}}
  .ld{{width:9px;height:9px;border-radius:50%;flex-shrink:0}}

  /* Repos */
  .repo{{
    display:block;text-decoration:none;
    background:{t['bg']};border:1px solid {t['border']};
    border-radius:10px;padding:.75rem .9rem;
    margin-bottom:.55rem;
    transition:border-color .2s,transform .15s;
    color:inherit;
  }}
  .repo:hover{{border-color:{t['accent']};transform:translateX(3px)}}
  .repo-name{{font-size:.85rem;font-weight:700;color:{t['accent']}}}
  .repo-desc{{font-size:.78rem;color:{t['muted']};margin-top:.25rem;line-height:1.4}}
  .repo-meta{{display:flex;gap:.6rem;margin-top:.4rem;font-size:.75rem;color:{t['muted']}}}

  /* Footer */
  .card-footer{{
    border-top:1px solid {t['border']};
    padding:.7rem 1.5rem;
    display:flex;justify-content:space-between;align-items:center;
    font-size:.72rem;color:{t['muted']};
  }}
</style>
</head>
<body>
<div class="card">
  <div class="banner"><span class="theme-badge">{emoji}</span></div>
  <div class="avatar-wrap">
    {'<img class="avatar" src="'+avatar_url+'" alt="'+name+'" />' if avatar_url else '<div class="avatar" style="display:flex;align-items:center;justify-content:center;font-size:2rem;background:'+t['bg']+'">🧑‍💻</div>'}
  </div>
  <div class="body">
    <div class="name">{name}</div>
    <div class="handle">@{username}</div>
    <div class="vibe">"{vibe}"</div>
    {('<div class="bio">'+bio+'</div>') if bio else ''}

    <div class="badges">{skill_badges(skills)}</div>

    {('<div class="fun-fact">'+fun_fact+'</div>') if fun_fact else ''}

    <div class="stats">
      <div class="stat"><div class="stat-val">{_fmt(public_repos)}</div><div class="stat-lbl">Repos</div></div>
      <div class="stat"><div class="stat-val">{_fmt(followers)}</div><div class="stat-lbl">Followers</div></div>
      <div class="stat"><div class="stat-val">{member_since}</div><div class="stat-lbl">Since</div></div>
    </div>

    {('<div class="section-title">Languages</div>'+lang_bar(top_langs)) if top_langs else ''}

    {('<div class="section-title">Top Repositories</div>'+repo_cards(top_repos)) if top_repos else ''}
  </div>

  <div class="card-footer">
    <span>{location or 'Earth 🌍'}</span>
    <span>⚡ Powered by Gemini 2.5 Flash</span>
  </div>
</div>
</body>
</html>"""

    return html


def _fmt(n: int | str) -> str:
    """Pretty-format large numbers: 12345 → '12.3k'."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return str(n)
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}k"
    return str(n)


# ---------------------------------------------------------------------------
# Tool 4 — save_card
# ---------------------------------------------------------------------------

@mcp.tool()
async def save_card(username: str, html: str) -> str:
    """
    Save the generated HTML card to static/cards/{username}.html.

    Args:
        username: GitHub username (used as the filename).
        html:     The complete HTML string from generate_card_html.

    Returns:
        The relative URL path to the saved card, e.g. '/static/cards/torvalds.html'.
    """
    STATIC_DIR.mkdir(parents=True, exist_ok=True)

    # Sanitise username to prevent path traversal
    safe_name = "".join(c for c in username if c.isalnum() or c in "-_")
    if not safe_name:
        raise ValueError(f"Invalid username: {username!r}")

    card_path = STATIC_DIR / f"{safe_name}.html"
    card_path.write_text(html, encoding="utf-8")

    return f"/static/cards/{safe_name}.html"


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    mcp.run(transport="sse", host="0.0.0.0", port=port)
