"""Groq-powered repo analysis and README writing.

Three calls:
  analyze()  -> understands the repo and lists questions where info is missing
  generate() -> writes the README in the chosen template
  refine()   -> applies a user's change request to an existing README

Requests are spread across several Groq API keys (see KeyPool). If no keys are
configured, the views fall back to the offline template writer (offline.py).
"""
import json
import re
import threading
import time

import groq
from django.conf import settings
from pydantic import BaseModel, Field, ValidationError

from .templates import SECTION_LABELS, TEMPLATES


class AIError(Exception):
    pass


class _TooLarge(Exception):
    """The request is over the per-minute token limit: retry with a smaller prompt."""


# ---- Structured output schemas --------------------------------------------

class Question(BaseModel):
    key: str = Field(description='short snake_case id, e.g. "live_demo_url"')
    question: str = Field(description='the question to show the user')
    reason: str = Field(description='why the README needs this')
    placeholder: str = Field(description='an example answer to show greyed out, or empty string')


class RepoAnalysis(BaseModel):
    project_summary: str
    project_type: str = Field(description='e.g. "Django web app", "CLI tool", "React library"')
    tech_stack: list[str]
    key_features: list[str]
    setup_steps: list[str]
    questions: list[Question]


class WrittenReadme(BaseModel):
    readme_markdown: str
    change_summary: list[str] = Field(description='short bullet points describing what was written or changed')


def _strict_schema(model):
    """Pydantic JSON schema -> Groq strict mode: every property required, no extra properties."""
    def fix(node):
        if isinstance(node, dict):
            node.pop('title', None)
            if node.get('type') == 'object' and 'properties' in node:
                node['additionalProperties'] = False
                node['required'] = list(node['properties'])
            for v in node.values():
                fix(v)
        elif isinstance(node, list):
            for v in node:
                fix(v)
        return node
    return fix(model.model_json_schema())


# ---- Key pool: balances requests across several API keys ----------------------------

class _RateLimited(Exception):
    """Every key is rate limited for this model; `wait` is seconds until the first frees up."""

    def __init__(self, wait, detail):
        super().__init__(detail)
        self.wait = wait


class KeyPool:
    """Round-robin over API keys. Groq rate limits are per model, so a key that hits a
    limit (HTTP 429) cools down *for that model only*, for as long as Groq asks
    (retry-after); the request moves on to the next key, then to the next model."""

    def __init__(self, keys):
        self.keys = [{'key': k, 'label': f'key {i + 1}', 'requests': 0, 'errors': 0, 'last_error': '',
                      'cooldown': {}, 'remaining_tokens': {}, 'invalid_until': 0.0}
                     for i, k in enumerate(keys)]
        self.clients = {k: groq.Groq(api_key=k, max_retries=0, timeout=120) for k in keys}
        self._next = 0
        self._lock = threading.Lock()

    def _blocked_until(self, entry, model):
        return max(entry['cooldown'].get(model, 0.0), entry['invalid_until'])

    def order(self, model):
        """Keys to try for one request: ready keys first, starting at the round-robin pointer."""
        with self._lock:
            n = len(self.keys)
            rotated = [self.keys[(self._next + i) % n] for i in range(n)]
            self._next = (self._next + 1) % n
        now = time.time()
        return sorted(rotated, key=lambda e: self._blocked_until(e, model) > now)

    def is_ready(self, entry, model):
        return self._blocked_until(entry, model) <= time.time()

    def cool_down(self, entry, model, seconds, reason):
        with self._lock:
            entry['cooldown'][model] = max(entry['cooldown'].get(model, 0.0), time.time() + seconds)
            entry['errors'] += 1
            entry['last_error'] = reason

    def mark_invalid(self, entry):
        with self._lock:
            entry['invalid_until'] = time.time() + 3600
            entry['errors'] += 1
            entry['last_error'] = 'invalid API key'

    def record_success(self, entry, model, headers):
        with self._lock:
            entry['requests'] += 1
            entry['last_error'] = ''
            rem = headers.get('x-ratelimit-remaining-tokens')
            if rem and rem.isdigit():
                entry['remaining_tokens'][model] = int(rem)

    def wait_for(self, model):
        return max(0.0, min(self._blocked_until(e, model) for e in self.keys) - time.time())

    def status(self):
        now, primary = time.time(), settings.GROQ_MODEL
        return [{'label': e['label'], 'requests': e['requests'], 'errors': e['errors'],
                 'remaining_tokens': e['remaining_tokens'].get(primary), 'last_error': e['last_error'],
                 'cooling_for': max(0, round(self._blocked_until(e, primary) - now))} for e in self.keys]


_pool = None
_pool_keys = None


def _get_pool():
    global _pool, _pool_keys
    keys = tuple(settings.GROQ_API_KEYS)
    if _pool is None or keys != _pool_keys:
        _pool, _pool_keys = KeyPool(list(keys)), keys
    return _pool


def ai_configured():
    return bool(settings.GROQ_API_KEYS)


def key_status():
    return _get_pool().status() if ai_configured() else []


SYSTEM = (
    'You are RepoDoc, an expert technical writer who writes README files for GitHub repositories. '
    'You are given a snapshot of a repository: metadata, languages, the file tree and excerpts of key files. '
    'Ground every claim in that snapshot or in answers the user gave. Never invent features, URLs, '
    'commands, environment variables, screenshots or results. Where something is unknown and the user '
    'did not supply it, either leave it out or use an obvious placeholder like `<your-value>`. '
    'Install and run commands must match the files present (e.g. requirements.txt -> pip install -r '
    'requirements.txt, package.json scripts -> npm run <script>). Links to files in the repository must '
    'use its default branch (given in the snapshot), never an assumed "main". "Badges" and "Table of '
    'contents" are elements, not sections: place badges in the header without a "Badges" heading. '
    'Output GitHub-flavored Markdown. '
    'Reply only with JSON matching the requested schema.'
)


def _retry_after(exc, default=30.0):
    try:
        return float(exc.response.headers.get('retry-after', default))
    except (TypeError, ValueError, AttributeError):
        return default


def _error_text(exc):
    try:
        return exc.response.json()['error']['message']
    except Exception:  # noqa: BLE001 - best effort message extraction
        return str(exc)


def _error_code(exc):
    try:
        return exc.response.json()['error'].get('code') or ''
    except Exception:  # noqa: BLE001
        return ''


def _model_params(model):
    """Per-model request options that keep the JSON answer clean."""
    if model.startswith('openai/gpt-oss'):
        return {'reasoning_effort': settings.GROQ_REASONING_EFFORT, 'include_reasoning': False}
    if model.startswith('qwen/'):
        return {'reasoning_format': 'hidden'}  # without this Qwen's thinking breaks JSON output
    return {}


def _request(model, messages, output_model, max_tokens):
    """One request on one model, trying each ready key once."""
    pool = _get_pool()
    params = dict(
        model=model, messages=messages, max_completion_tokens=max_tokens,
        response_format={'type': 'json_schema', 'json_schema': {
            'name': output_model.__name__, 'strict': model in settings.GROQ_STRICT_MODELS,
            'schema': _strict_schema(output_model)}},
        **_model_params(model),
    )
    last, rate_limited = 'no usable keys', False
    for entry in pool.order(model):
        if not pool.is_ready(entry, model):
            rate_limited = rate_limited or entry['invalid_until'] <= time.time()
            continue
        try:
            raw = pool.clients[entry['key']].chat.completions.with_raw_response.create(**params)
        except groq.RateLimitError as exc:
            pool.cool_down(entry, model, _retry_after(exc), 'rate limited')
            last, rate_limited = f"{entry['label']}: {_error_text(exc)}", True
            continue
        except groq.AuthenticationError:
            pool.mark_invalid(entry)
            last = f"{entry['label']} was rejected by Groq (invalid API key)"
            continue
        except groq.APIStatusError as exc:
            msg, code = _error_text(exc), _error_code(exc)
            if exc.status_code == 413 or code == 'request_too_large' or 'too large' in msg.lower():
                raise _TooLarge(msg) from exc
            if exc.status_code == 404 or code in ('model_not_found', 'model_decommissioned', 'json_validate_failed'):
                raise AIError(f'MODEL:{msg}') from exc
            if exc.status_code in (400, 422):
                raise AIError(f'Groq rejected the request: {msg}') from exc
            pool.cool_down(entry, model, 10, f'HTTP {exc.status_code}')
            last = f"{entry['label']}: HTTP {exc.status_code} {msg}"
            continue
        except (groq.APIConnectionError, groq.APITimeoutError) as exc:
            last = f'Could not reach Groq: {exc}'
            continue
        pool.record_success(entry, model, raw.headers)
        return raw.parse()
    if rate_limited:
        raise _RateLimited(pool.wait_for(model), last)
    raise AIError(f'MODEL:{last}')


def _call(output_model, build_prompt, max_tokens):
    """Runs a prompt through the model chain. Rate limits are per model on Groq, so when one
    model's limit is used up the next model is tried at once; if every model is limited, wait
    for the first one to free up (at most GROQ_MAX_WAIT seconds). Oversized prompts are trimmed.
    Returns (parsed_output, model_used)."""
    models = [settings.GROQ_MODEL] + [m for m in settings.GROQ_FALLBACK_MODELS if m != settings.GROQ_MODEL]
    sizes = {m: settings.GROQ_CONTEXT_CHARS for m in models}
    errors = []
    for _round in range(3):
        waits = {}
        for model in models:
            for _ in range(4):
                prompt = build_prompt(sizes[model])
                messages = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt}]
                try:
                    response = _request(model, messages, output_model, max_tokens)
                except _TooLarge as exc:
                    errors.append(f'{model}: {exc}')
                    sizes[model] = int(min(sizes[model], len(prompt)) * 0.6)
                    if sizes[model] < 3000:
                        break
                    continue
                except _RateLimited as exc:
                    waits[model] = exc.wait
                    errors.append(f'{model}: {exc}')
                    break
                except AIError as exc:
                    if str(exc).startswith('MODEL:'):
                        errors.append(f'{model}: {str(exc)[6:]}')
                        break
                    raise
                choice = response.choices[0]
                if choice.finish_reason == 'length':
                    raise AIError('The answer was cut off. Raise GROQ_MAX_TOKENS in .env, or choose fewer sections.')
                try:
                    return output_model.model_validate(json.loads(choice.message.content or '')), model
                except (ValueError, ValidationError) as exc:
                    errors.append(f'{model} returned invalid JSON: {exc}')
                    break
        if not waits:
            break
        model, wait = min(waits.items(), key=lambda kv: kv[1])
        if wait > settings.GROQ_MAX_WAIT:
            break
        models = [model] + [m for m in models if m != model]  # retry the first model to free up
        time.sleep(wait + 0.5)

    detail = errors[-1] if errors else 'unknown error'
    if any('tokens per minute' in e.lower() or 'rate limit' in e.lower() for e in errors[-3:]):
        raise AIError('Groq rate limit reached on every model. Wait a minute and try again. '
                      'Tip: a second API key from a different Groq account doubles the limit.')
    if 'too large' in detail.lower():
        raise AIError('The repository is too large for your Groq per-minute token limit, even after trimming. '
                      'Lower GROQ_CONTEXT_CHARS / GROQ_MAX_TOKENS in .env or upgrade the Groq plan.')
    raise AIError(f'Groq could not complete the request: {detail}')


# ---- Prompt building ----------------------------------------------------------

def _clip(text, limit, what='characters'):
    if len(text) <= limit:
        return text
    return text[:limit] + f'\n... [excerpt: first {limit} of {len(text)} {what}]'


def repo_snapshot(context, original_readme=None, budget=16000):
    """A compact text picture of the repo that fits in `budget` characters."""
    head = '\n'.join([
        '<repository>',
        f"Name: {context['full_name']}",
        f"URL: {context.get('html_url', '')}",
        f"Description: {context.get('description') or '(none)'}",
        f"Homepage: {context.get('homepage') or '(none)'}",
        f"Topics: {', '.join(context.get('topics', [])) or '(none)'}",
        f"License: {context.get('license') or '(none detected)'}",
        f"Default branch: {context.get('default_branch')}",
        f"Stars: {context.get('stars')}  Forks: {context.get('forks')}",
        f"Languages (bytes): {json.dumps(context.get('languages', {}))}",
        '</repository>',
    ])
    tree = '\n'.join(context.get('tree', [])) or '(empty repository)'
    tree = _clip(tree, int(budget * 0.2))
    partial = ' note="partial listing"' if context.get('tree_truncated') or tree.endswith(']') else ''
    parts = [head, f"<file_tree total=\"{context.get('tree_total', 0)}\"{partial}>\n{tree}\n</file_tree>"]

    readme_part = ''
    if original_readme is not None:
        readme_part = '<current_readme>\n' + (_clip(original_readme, int(budget * 0.2))
                                              if original_readme else '(this repository has no README yet)') \
                      + '\n</current_readme>'

    remaining = budget - sum(len(p) for p in parts) - len(readme_part)
    for path, text in context.get('key_files', {}).items():
        if remaining < 400:
            break
        piece = f'<file path="{path}">\n{_clip(text, min(len(text), remaining - 60, 4000))}\n</file>'
        parts.append(piece)
        remaining -= len(piece)
    if readme_part:
        parts.append(readme_part)
    return '\n\n'.join(parts)


def _style_block(template_key, sections, instructions):
    t = TEMPLATES[template_key]
    wanted = ', '.join(SECTION_LABELS[s] for s in sections if s in SECTION_LABELS) or 'whatever fits'
    lines = [
        f"<template name=\"{t['name']}\">{t['guidance']}</template>",
        f'<sections_to_include>{wanted}</sections_to_include>',
    ]
    if instructions.strip():
        lines.append(f'<user_requirements>{instructions.strip()}</user_requirements>')
    return '\n'.join(lines)


# ---- Public API ---------------------------------------------------------------------

def analyze(context, original_readme, template_key, sections, instructions):
    def prompt(budget):
        return (
            f'{repo_snapshot(context, original_readme, budget)}\n\n'
            f'{_style_block(template_key, sections, instructions)}\n\n'
            'Analyze this repository so a README can be written in the template above. '
            'Then list the questions you need the user to answer: only information that the README needs '
            'for the requested sections and that cannot be found in the snapshot (for example a live demo '
            'URL, the intended audience, required API keys, the license if none is detected, author contact, '
            'screenshots). Ask at most 5 questions, most important first. If nothing important is missing, '
            'return an empty questions list.'
        )
    return _call(RepoAnalysis, prompt, max_tokens=2500)


def generate(context, original_readme, template_key, sections, instructions, analysis, answers):
    answered = {k: v for k, v in answers.items() if v.strip()}

    def prompt(budget):
        return (
            f'{repo_snapshot(context, original_readme, budget)}\n\n'
            f'<analysis>{json.dumps(analysis)}</analysis>\n\n'
            f'<user_answers>{json.dumps(answered) if answered else "(none)"}</user_answers>\n\n'
            f'{_style_block(template_key, sections, instructions)}\n\n'
            'Write a complete, polished README.md for this repository in the template style above, '
            'covering the requested sections. Keep any genuinely useful facts from the current README. '
            'Questions the user skipped should become placeholders or be omitted, never guesses. '
            'Return the Markdown and a short summary of what you wrote.'
        )
    return _call(WrittenReadme, prompt, max_tokens=settings.GROQ_MAX_TOKENS)


def refine(context, current_readme, template_key, change_request):
    t = TEMPLATES[template_key]

    def prompt(budget):
        # The README being edited is never trimmed; only the repo snapshot shrinks.
        return (
            f'{repo_snapshot(context, None, max(2000, budget - len(current_readme)))}\n\n'
            f"<template name=\"{t['name']}\">{t['guidance']}</template>\n\n"
            f'<readme_to_edit>\n{current_readme}\n</readme_to_edit>\n\n'
            f'<change_request>{change_request}</change_request>\n\n'
            'Apply the change request to the README above. Change only what the request asks for (plus '
            'anything needed to keep the document consistent) and keep everything else as it is. '
            'Return the full updated Markdown and a short list of the changes you made.'
        )
    return _call(WrittenReadme, prompt, max_tokens=settings.GROQ_MAX_TOKENS)
