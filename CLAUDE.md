# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A static website for [Integral Altruism](https://integralaltruism.com), hosted on GitHub Pages (`emc031.github.io`) with a custom domain set via `CNAME`. No build step and no framework — everything is plain HTML/CSS, plus `vendor/marked.min.js` (marked v12.0.2) to render the markdown content.

## Development

Serve it locally (opening `index.html` directly won't work, because browsers block `fetch` on `file://`, so the markdown sections stay empty):

```bash
python3 -m http.server 8080
# then visit http://localhost:8080
```

Deploy by pushing to `main`; GitHub Pages publishes automatically.

## Structure

- `index.html` — the entire site apart from the text below: inline CSS, content, and a small JS snippet that loads the markdown sections
- `content/theory.md`, `content/practice.md` — the text of the "in theory" and "in practice" sections. Loaded into the `<div data-md="...">` elements at page load and rendered with `marked`; links are made to open in a new tab automatically.
- `inta.svg` — master logo artwork (has a solid white background, so it is not used on the page directly). The page uses derived transparent versions: `images/logo-terracotta.svg` (faint watermark behind the hero title, `.hero-bg-logo`, tinted terracotta `#b5451b` — the warm 'heart' colour alongside moss green and blueprint blue) from `inta.svg`, and `images/logo-small-ink.svg` (nav) from `inta_small.svg`, a simplified mark drawn for small sizes (also has a white background). These were generated from `inta.svg` by turning its paths into an SVG mask, with a slightly heavier stroke; if `inta.svg` changes, they must be regenerated.
- `inta_retreat.png` — retreat photo in the "in practice" section
- `images/` — public-domain botanical plates (source JPGs) and the processed cut-outs used on the page (`.webp` with transparency). `images/SOURCES.md` records where each came from. `hero-fern.webp` is the fern growing up the left edge of the hero (hidden below 1250px); `specimen-*.webp` are the moss specimens in the page margins beside each section (`<figure class="specimen left|right">`, shown only at ≥1250px); `undergrowth.webp` is the strip above the footer. `cyanotype-ferns.webp` (Anna Atkins cyanotype, beside the photo) and `specimen-diatom.webp` (Haeckel diatom in blueprint blue, beside Career Prism) are the 'reason/technology' counterparts to the plants. Specimen captions are: number, scale bar, Chinese name (glyphs loaded via a Noto Serif TC `text=` subset — add new characters to that font URL). Source `.jpg` plates are gitignored.
- `career_prism/` — web app live at `integralaltruism.com/career_prism`. Files:
  - `index.html` — frontend UI only; no LLM logic. Password gate on load (skipped when running locally). Enter submits, Shift+Enter adds newline. Styled to match the main site (same tokens, fonts, nav, hairline frame with ruler ticks, diatom specimen in the margin). Each archetype card takes its top rule colour from `border` in `config.py`. Uses `../vendor/marked.min.js` to render markdown responses. `BACKEND_URL` auto-switches between `localhost:5000` (local) and the Railway URL (production) based on `window.location`.
  - `server.py` — Flask backend. Exposes two endpoints:
    - `POST /api/auth` — checks password, returns 200 or 401. Password check skipped when Flask is in debug mode (i.e. local).
    - `POST /api/dialogue` — accepts `{job, password}`, fetches URL content if needed, calls the LLM once per archetype in parallel, returns array of `{name, intro, intro_label, bg, border, full, summary}`
  - `config.py` — all user-facing config: `MODEL` (LiteLLM model string), `QUESTION` (prompt appended after each archetype description), and `ARCHETYPES` array (name, description, bg, border, intro, intro_label). Add entries to `ARCHETYPES` to add more archetypes.
  - `config_local.py` — gitignored; contains `LLM_API_KEY = "..."` and `WEBSITE_PASSWORD = "..."`.
  - `requirements.txt` — Python dependencies. Install into the venv with `pip install -r requirements.txt`.
  - `Dockerfile` — used by Railway for production deployment. Installs Python deps and Playwright/Chromium.
  - `railway.toml` — tells Railway to use the Dockerfile builder.
  - `venv/` — gitignored Python virtual environment.

**LLM provider:** uses [LiteLLM](https://docs.litellm.ai/) so the provider is swappable via `MODEL` in `config.py`. Examples: `"claude-haiku-4-5-20251001"` (Anthropic), `"gemini/gemini-2.5-flash-lite"` (Google), `"gpt-4o"` (OpenAI). The `LLM_API_KEY` in `config_local.py` should match whichever provider is selected.

**URL fetching:** if the user pastes a URL, `server.py` uses Playwright (headless Chromium) to fetch and parse the page, bypassing bot-detection. Plain text input is passed straight through.

**Response format:** the LLM is instructed to return its full assessment, then `===SUMMARY===`, then a short summary paragraph. `server.py` splits on this delimiter and returns both `full` and `summary` fields. The UI types out the summary with a typewriter animation, with a "Read more" button that expands to the full response with a fade transition.

**Deployment:** the Flask backend runs on [Railway](https://railway.app), configured via `Dockerfile` and `railway.toml` (root directory set to `career_prism/` in Railway settings). Required Railway environment variables: `LLM_API_KEY`, `WEBSITE_PASSWORD`. The frontend (`index.html`) is served statically via GitHub Pages as part of the main site.

**To run locally:**
```bash
source career_prism/venv/bin/activate
python career_prism/server.py
# then open career_prism/index.html in a browser (no password required locally)
```
- `three_doors/` — the Three Doors questionnaire, live at `integralaltruism.com/three_doors` and linked from a banner under Career Prism on the home page. One static `index.html` (inline CSS/JS, the site's design tokens and fonts). Three questions (where you are stuck, why, what would make the difference) route to the hand, head or heart, then show a first step, three resources from that side and one from another side. The resource list is built into the page (`FALLBACK`); edit it there. `SHEET_URL` can point to a published Google Sheet (CSV) that replaces the built-in list, but it is empty for now because the old published sheet had outdated resources.
  - **Votes:** each resource has up/down arrows. Votes are stored by the Career Prism Railway server (`career_prism/votes.py`, see below), keyed by a random voter id the browser keeps in `localStorage`. Every resource starts at 2; results draw resources at random weighted by score, so well-liked ones come up more often and anything at 0 or below stops appearing. If the server can't be reached the arrows are simply hidden. `VOTE_API` switches between `localhost:5000` and the Railway URL like Career Prism's `BACKEND_URL`.
  - **Full list and suggestions:** each results section has a "See all … resources" link to a browse view of that side (sorted by votes), with a form to suggest a new resource. Suggestions are held as pending and only appear once approved on the review screen at `three_doors/#review`, which asks for `WEBSITE_PASSWORD`. Approved suggestions start at 2 like the rest.
  - `career_prism/votes.py` — Flask blueprint registered in `server.py`, separate from the Career Prism logic. `GET /api/votes?voter=ID` returns `{totals, mine, added}` (`added` = approved suggestions); `POST /api/vote` takes `{voter, link, value}` with value -1, 0 (remove) or 1. `POST /api/suggest` takes `{voter, col, t, u, b, f}`; `POST /api/suggestions` and `POST /api/suggestions/review` (`{password, id, action: approve|reject}`) drive the review screen. Stored in SQLite at `VOTES_DB` (default `career_prism/votes.db`, gitignored). **On Railway, mount a volume (e.g. at `/data`) and set `VOTES_DB=/data/votes.db`**, otherwise votes are wiped on every redeploy.
- `CNAME` — sets custom domain to `integralaltruism.com`

## Design tokens (CSS variables in `index.html`)

| Variable | Value | Use |
|---|---|---|
| `--bg` | `#f3f0e8` | page background (paper) |
| `--ink` | `#1b1f1a` | body text, strong rules |
| `--ink-muted` | `#5d6157` | secondary text, labels |
| `--accent` | `#2f5d3a` | moss green: links, CTA buttons, section numbers |
| `--accent-deep` | `#1f3f28` | button hover |
| `--accent-light` | `#e4ead3` | callout background |
| `--chartreuse` | `#b9c94b` | decorative highlight |
| `--coral` | `#d9786a` | small decorative accent |
| `--blue` | `#1f4e79` | blueprint accent for the "reason/technology" layer: ruler ticks down the right of the frame, photo crosshairs, section and specimen numbers, scale bars |
| `--border` | `#cdc8bc` | hairline section dividers, page frame |
| `--max-w` | `720px` | content column width |

Fonts are loaded from Google Fonts: **Cormorant Garamond** (`--serif`: headings, logo, reading titles), **IBM Plex Mono** (`--mono`: nav, small `.meta` labels, captions) and **DM Sans** (body).

The aesthetic is modelled on the posters/prints in `inspiration/` (botanical, editorial, hairline-ruled). Content sits in a `.sheet` frame with hairline side borders.

## Content sections

The page has three `<section>` blocks identified by `id`: `#theory`, `#practice`, and `#reading`. The reading section uses a CSS grid (`reading-grid`) with columns keyed by topic (Rationality, AI, EA & Cause Prioritisation).

External links in the nav, footer, reading section and the `.link-tiles` buttons below the group photo are plain `<a target="_blank">` tags — update them directly in `index.html` when URLs change. Links in `#theory` and `#practice` live in `content/*.md`.
