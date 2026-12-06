# 📘 RepoDoc

A Django web app that fetches GitHub repositories, shows their README, analyzes the code with AI on Groq
and writes a new README in the style you choose. If it needs information it can't find in the code,
it asks you first. Every version can be compared with the original as **rendered output**, **raw
Markdown code**, and a **line-by-line diff**.

## Features

- **Fetch**: browse all public repos of a user, or open `owner/repo` / a GitHub URL directly
- **Current README**: rendered GitHub-style (badges, centered HTML, alerts, task lists, Mermaid), plus raw code view
- **6 README templates**: Modern Showcase, Clean Minimal, Professional, Fun & Friendly, Developer Quickstart, Research/Academic
- **Pick your sections** and write free-form requirements ("target beginners", "keep it under 150 lines"…)
- **Clarifying questions**: the AI lists what's missing (demo URL, license, audience…) and you answer or skip
- **Change requests**: "add a Docker section", "translate to Hindi" → a new version each time
- **Compare**: Output (side by side), Code (side by side), Changes (diff with word highlights), against the original or any version
- **GitHub look**: the whole app uses GitHub's design (light and dark, following your system setting)
- **7 README preview themes**: GitHub Light/Dark, Dracula, Nord, Solarized, Paper, Terminal
- **Two Groq keys, balanced**: requests rotate between keys; a rate-limited key cools down and the other takes over
- **Download** `README.md` or copy the Markdown
- **Offline mode**: works without API keys using a metadata-based template writer

## Setup

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # then put your keys in .env
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000.

### Keys (`.env`)

| Variable | Needed? | What for |
|---|---|---|
| `GROQ_API_KEY_1`, `GROQ_API_KEY_2` | Recommended | AI analysis, questions, README writing, change requests. Get keys at https://console.groq.com/keys. Or use `GROQ_API_KEYS=k1,k2,...` |
| `GITHUB_TOKEN` | Optional | Raises GitHub's limit from 60 to 5000 requests/hour; reads private repos |
| `GROQ_MODEL` | Optional | Defaults to `openai/gpt-oss-120b` (strict JSON output, 131K context) |
| `GROQ_FALLBACK_MODELS` | Optional | Defaults to `qwen/qwen3.8-27b,openai/gpt-oss-20b`. Each Groq model has its own per-minute limit, so these take over when the main model's limit is used up |
| `GROQ_REASONING_EFFORT` | Optional | `low`, `medium` (default) or `high` |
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
│   ├── ai.py         # Groq: key pool, analyze -> questions -> generate / refine (JSON schema output)
│   ├── offline.py    # fallback writer when no API key is set
│   ├── templates.py  # README style templates and sections
│   └── render.py     # Markdown -> sanitized HTML, side-by-side diff, preview themes
├── models.py         # Repository, ReadmeDraft, ReadmeVersion
└── views.py
templates/            # Django HTML templates
static/               # CSS (app + markdown themes) and JS
```

1. `github.fetch_repo` collects metadata, languages, the file tree and up to 25 key files (manifests, entry points, package sources).
2. `ai.analyze` asks the model what the project is and which questions to ask (max 5).
3. `ai.generate` writes the README using the template, sections, your requirements and answers.
4. `ai.refine` applies a change request to a version and returns a summary of what changed.

Every AI call goes through `KeyPool`: keys are used round-robin; a key that gets HTTP 429 cools
down for Groq's `retry-after` time and the request moves to the next key. If all keys are busy
the request moves straight to the next fallback model (separate limit). Only if every model is limited does it
wait for the first to free up (`GROQ_MAX_WAIT`, default 60 s). Each version records which model wrote it.

README HTML from GitHub is sanitized with `nh3` before display.
