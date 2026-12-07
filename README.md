# 📘 RepoDoc

**Live app: [repodoc-mocha.vercel.app](https://repodoc-mocha.vercel.app/)**

A Django web app that fetches GitHub repositories, shows their README, analyzes the code with AI (Groq and NVIDIA)
and writes a new README in the style you choose. If it needs information it can't find in the code,
it asks you first. Every version can be compared with the original as **rendered output**, **raw
Markdown code**, and a **line-by-line diff**.

![RepoDoc screenshot 1](docs/images/screenshot-1.png)

![RepoDoc screenshot 2](docs/images/screenshot-2.png)

## Features

- **Fetch**: browse all public repos of a user, or open `owner/repo` / a GitHub URL directly
- **Current README**: rendered GitHub-style (badges, centered HTML, alerts, task lists, Mermaid), plus raw code view
- **6 README templates**: Modern Showcase, Clean Minimal, Professional, Fun & Friendly, Developer Quickstart, Research/Academic
- **GitHub profile READMEs**: open `you/you` and RepoDoc writes about *you* (first person, from your GitHub profile,
  your repositories and your current README) with 5 profile templates: Classic, Dashboard, Resume, Minimal, Creative.
  Skill icons are checked against skillicons.dev and against your own repos; stats widgets always use your username
- **Pick your sections** and write free-form requirements ("target beginners", "keep it under 150 lines"…)
- **Clarifying questions**: the AI lists what's missing (demo URL, license, audience…) and you answer or skip
- **Change requests**: "add a Docker section", "translate to Hindi" → a new version each time
- **Compare**: Output (side by side), Code (side by side), Changes (diff with word highlights), against the original or any version
- **GitHub look**: the whole app uses GitHub's design (light and dark, following your system setting)
- **7 README preview themes**: GitHub Light/Dark, Dracula, Nord, Solarized, Paper, Terminal
- **Two providers, balanced**: Groq (`gpt-oss-120b`) and NVIDIA (`nemotron-3-ultra-550b-a55b`) take turns; a rate-limited one cools down and the other takes over
- **Download** `README.md` or copy the Markdown
- **Public-ready**: landing page with SEO copy and structured data, Privacy Policy and Terms, self-service account deletion, password reset, AI usage limits, mobile layout with unified diffs
- **Accounts**: sign up with username, email and password; sign in with either. Every user sees only their own drafts
- **PostgreSQL** storage (SQLite fallback for quick local use)
- **Offline mode**: works without API keys using a metadata-based template writer

## Setup

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # then fill in .env
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000 and **sign up**. The first account you create takes over any drafts made
before accounts existed. For the admin site (`/admin/`), run `python manage.py createsuperuser`.

### PostgreSQL

1. Install PostgreSQL from https://www.postgresql.org/download/windows/ (remember the password you set for the `postgres` user).
2. Create a database and user (in **SQL Shell (psql)**, signed in as `postgres`):
   ```sql
   CREATE USER repodoc WITH PASSWORD 'choose-a-password';
   CREATE DATABASE repodoc OWNER repodoc;
   ```
3. In `.env`, set `DATABASE_URL=postgres://repodoc:choose-a-password@localhost:5432/repodoc`
4. Create the tables, then copy your existing SQLite data over (once):
   ```powershell
   python manage.py migrate
   python manage.py import_sqlite
   ```

Without `DATABASE_URL`, RepoDoc uses `db.sqlite3`.

### Deploying to Vercel

RepoDoc is set up for Vercel's zero-config Django support (`vercel.json`, `build.py`, `.vercelignore`).

1. `npx vercel login`, then `npx vercel link` in this folder.
2. In the Vercel dashboard: **Storage → Create → Neon (Postgres)** and connect it to the project
   (this adds `DATABASE_URL`). Vercel has no disk, so a hosted database is required.
3. Push your settings from `.env` (API keys, contact details) and a fresh secret key:
   `powershell -ExecutionPolicy Bypass -File scripts\vercel_env_push.ps1`
4. `npx vercel --prod`. Each deploy runs `build.py`: migrations, the cache table and static files.

On Vercel the app turns debug off, trusts Vercel's proxy for visitor IPs, allows its `*.vercel.app`
addresses, and keeps AI calls under the 300-second function limit. Add a `GITHUB_TOKEN` (a token with no
extra permissions is enough): without one, all visitors share GitHub's 60 requests per hour.

### Deploying to production

1. Set these in the server's environment: `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`,
   `SITE_URL`, `DATABASE_URL`, your AI keys, and `EMAIL_HOST` settings for password-reset emails.
   For the Privacy Policy and Terms, also set `SITE_OPERATOR`, `CONTACT_EMAIL` and `LEGAL_JURISDICTION`,
   and have the pages reviewed by someone qualified for your country.
2. Run once per release:
   ```bash
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py createcachetable      # rate-limit counters
   python manage.py collectstatic --noinput
   ```
3. Start the app behind HTTPS (nginx, Caddy or your platform's proxy). README writing can take up to two minutes,
   so give the web server a long timeout:
   ```bash
   gunicorn repodoc.wsgi --workers 3 --timeout 300
   ```
4. Check the configuration with `python manage.py check --deploy`.

What production mode adds: HTTPS redirect and secure cookies, HSTS, compressed cache-busted static files (WhiteNoise),
friendly error messages for visitors (details go to the server log), custom 404/500 pages, per-user AI limits,
login and signup throttling, `robots.txt`, `sitemap.xml`, and noindex on every private page.

### Keys (`.env`)

| Variable | Needed? | What for |
|---|---|---|
| `GROQ_API_KEY_1` | Recommended | Groq key from https://console.groq.com/keys. A `GROQ_API_KEY_2` only helps if it's from a different Groq account |
| `NVIDIA_API_KEY` | Recommended | NVIDIA key from https://build.nvidia.com, for `nvidia/nemotron-3-ultra-550b-a55b` |
| `DJANGO_SECRET_KEY` | Yes | Signs sessions and cookies; keep it private |
| `DATABASE_URL` | Recommended | PostgreSQL connection (see above). Empty = SQLite |
| `GITHUB_TOKEN` | Optional | Raises GitHub's limit from 60 to 5000 requests/hour; reads private repos |
| `GROQ_MODEL` | Optional | Defaults to `openai/gpt-oss-120b` (strict JSON output, 131K context) |
| `GROQ_FALLBACK_MODELS` | Optional | Defaults to `qwen/qwen3.8-27b,openai/gpt-oss-20b`. Each Groq model has its own per-minute limit, so these take over when the main model's limit is used up |
| `GROQ_REASONING_EFFORT` | Optional | `low`, `medium` (default) or `high` |
| `NVIDIA_MODEL`, `NVIDIA_THINKING` | Optional | Defaults to Nemotron 3 Ultra with thinking off (faster) |
| `NVIDIA_CONTEXT_CHARS`, `NVIDIA_MAX_TOKENS` | Optional | NVIDIA gets a bigger repo snapshot (40000 chars) and longer answers (8192 tokens) |
| `GROQ_CONTEXT_CHARS`, `GROQ_MAX_TOKENS` | Optional | Prompt and answer size (14000 chars / 4000 tokens). Raise them on a paid Groq plan |

**About Groq limits:** Groq rate limits are per *account*. Two keys from two different accounts
double your limits; two keys from the same account share one limit (balancing still spreads the
requests, but doesn't add capacity). The free plan allows about 8K tokens per minute, so RepoDoc
sends a compact snapshot of the repo and automatically trims it further if a request is too large.

## How it works

```
core/
├── services/
│   ├── github.py     # GitHub REST: repos, README, file tree, key files
│   ├── ai.py         # AI pool (Groq + NVIDIA): analyze -> questions -> generate / refine
│   ├── offline.py    # fallback writer when no API key is set
│   ├── templates.py  # README style templates and sections
│   └── render.py     # Markdown -> sanitized HTML, side-by-side diff, preview themes
├── models.py         # Repository, ReadmeDraft (owned by a user), ReadmeVersion
├── views.py          # pages + signup / account
├── forms.py          # signup and login forms
├── auth_backends.py  # sign in with username or email
├── tests.py          # account and access tests: python manage.py test core
└── management/commands/import_sqlite.py   # copy SQLite data into PostgreSQL
templates/            # Django HTML templates
static/               # CSS (app + markdown themes) and JS
```

1. `github.fetch_repo` collects metadata, languages, the file tree and up to 25 key files (manifests, entry points, package sources).
2. `ai.analyze` asks the model what the project is and which questions to ask (max 5).
3. `ai.generate` writes the README using the template, sections, your requirements and answers.
4. `ai.refine` applies a change request to a version and returns a summary of what changed.

Every AI call goes through a pool of targets, one per (provider, key, model):

1. The main targets (Groq `gpt-oss-120b`, NVIDIA Nemotron) take turns, so load is balanced.
2. A target that gets HTTP 429 cools down for the provider's `retry-after` and the request moves on.
3. Groq's fallback models (`qwen3.8-27b`, `gpt-oss-20b`) come last; each has its own Groq limit.
4. Only if everything is limited does it wait for the first target to free up (`AI_MAX_WAIT`).

Groq answers use strict JSON-schema output. NVIDIA's hosted API has no structured output, so
the README is requested between `<readme>` tags and the analysis as JSON, then validated.
Each saved version records which model wrote it.

README HTML from GitHub is sanitized with `nh3` before display.
