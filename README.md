# 📘 RepoDoc

**Live app: [repodoc-mocha.vercel.app](https://repodoc-mocha.vercel.app/)**

A Django web app that fetches GitHub repositories, shows their README, analyzes the code with AI (Groq and NVIDIA)
and writes a new README in the style you choose. If it needs information it can't find in the code,
it asks you first. Every version can be compared with the original as **rendered output**, **raw
Markdown code**, and a **line-by-line diff**.

<img width="2558" height="1202" alt="Screenshot 2026-12-08 200933" src="https://github.com/user-attachments/assets/59f77539-0f33-452b-abdc-9cd5e413dcb1" />

<img width="2528" height="1212" alt="image" src="https://github.com/user-attachments/assets/c94a6776-fbd8-4b7a-a024-e9b0fc5cea3c" />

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
