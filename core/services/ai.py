"""AI repo analysis and README writing, across several providers (Groq and NVIDIA).

Three calls:
  analyze()  -> understands the repo and lists questions where info is missing
  generate() -> writes the README in the chosen template
  refine()   -> applies a user's change request to an existing README

Every request goes through a pool of *targets*: one (provider, API key, model) each.
The main targets (Groq's main model on each Groq key, and NVIDIA's model) take turns,
so load is balanced. A target that is rate limited cools down for as long as the
provider asks and the request moves to the next target; fallback models come last.
If no keys are configured, the views use the offline template writer (offline.py).
"""
import json
import re
import threading
import time

import openai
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
    """Pydantic JSON schema -> strict mode: every property required, no extra properties."""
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


# ---- Providers and targets ------------------------------------------------------------

GROQ_BASE_URL = 'https://api.groq.com/openai/v1'


def _build_targets():
    """One target per (provider, key, model). Returns (targets, primary_targets)."""
    targets, primaries = [], []
    groq_keys = settings.GROQ_API_KEYS
    groq_models = [settings.GROQ_MODEL] + [m for m in settings.GROQ_FALLBACK_MODELS if m != settings.GROQ_MODEL]
    for i, key in enumerate(groq_keys, 1):
        client = openai.OpenAI(api_key=key, base_url=GROQ_BASE_URL, max_retries=0, timeout=120)
        label = 'Groq key' if len(groq_keys) == 1 else f'Groq key {i}'
        for j, model in enumerate(groq_models):
            t = dict(provider='groq', label=label, key_id=f'groq{i}', client=client, model=model,
                     strict=model in settings.GROQ_STRICT_MODELS,
                     context_chars=settings.GROQ_CONTEXT_CHARS, max_tokens=settings.GROQ_MAX_TOKENS)
            targets.append(t)
            if j == 0:
                primaries.append(t)
    for i, key in enumerate(settings.NVIDIA_API_KEYS, 1):
        client = openai.OpenAI(api_key=key, base_url=settings.NVIDIA_BASE_URL, max_retries=0, timeout=settings.NVIDIA_TIMEOUT)
        label = 'NVIDIA key' if len(settings.NVIDIA_API_KEYS) == 1 else f'NVIDIA key {i}'
        t = dict(provider='nvidia', label=label, key_id=f'nvidia{i}', client=client, model=settings.NVIDIA_MODEL,
                 strict=False, context_chars=settings.NVIDIA_CONTEXT_CHARS, max_tokens=settings.NVIDIA_MAX_TOKENS)
        targets.append(t)
        primaries.append(t)
    for t in targets:
        t.update(cooldown_until=0.0, requests=0, errors=0, last_error='', remaining_tokens=None)
    return targets, primaries


class Pool:
    def __init__(self):
        self.targets, self.primaries = _build_targets()
        self._next = 0
        self._key_next = {}
        self._lock = threading.Lock()

    def order(self):
        """Targets to try for one request: the main targets, alternating between providers
        (Groq, NVIDIA, Groq, ...) and rotating keys within a provider, then every fallback
        model. Ready ones first."""
        with self._lock:
            groups = {}
            for t in self.primaries:
                groups.setdefault(t['provider'], []).append(t)
            providers = list(groups)
            n = len(providers)
            providers = [providers[(self._next + i) % n] for i in range(n)] if n else []
            self._next = (self._next + 1) % max(n, 1)
            rotated = []
            for p in providers:
                keys = groups[p]
                k = self._key_next.get(p, 0)
                rotated += [keys[(k + i) % len(keys)] for i in range(len(keys))]
            if providers:  # the provider going first this time also moves to its next key
                self._key_next[providers[0]] = (self._key_next.get(providers[0], 0) + 1) % len(groups[providers[0]])
        rest = [t for t in self.targets if t not in rotated]
        now = time.time()
        return sorted(rotated + rest, key=lambda t: t['cooldown_until'] > now)  # stable: keeps the rotation

    def cool_down(self, target, seconds, reason, whole_key=False):
        with self._lock:
            hit = [t for t in self.targets if t['key_id'] == target['key_id']] if whole_key else [target]
            for t in hit:
                t['cooldown_until'] = max(t['cooldown_until'], time.time() + seconds)
            target['errors'] += 1
            target['last_error'] = reason

    def record_success(self, target, headers):
        with self._lock:
            target['requests'] += 1
            target['last_error'] = ''
            rem = headers.get('x-ratelimit-remaining-tokens')
            if rem and rem.isdigit():
                target['remaining_tokens'] = int(rem)

    def wait_time(self):
        return max(0.0, min(t['cooldown_until'] for t in self.targets) - time.time()) if self.targets else 0.0

    def status(self):
        """One row per API key, for the header badge."""
        now, rows = time.time(), {}
        for t in self.targets:
            row = rows.setdefault(t['key_id'], {'label': t['label'], 'provider': t['provider'], 'model': t['model'],
                                                'requests': 0, 'errors': 0, 'remaining_tokens': None,
                                                'last_error': '', 'cooling_for': None})
            row['requests'] += t['requests']
            row['errors'] += t['errors']
            row['last_error'] = row['last_error'] or t['last_error']
            if t in self.primaries:  # show the key's main model state
                row['cooling_for'] = max(0, round(t['cooldown_until'] - now))
                row['remaining_tokens'] = t['remaining_tokens']
        return list(rows.values())


_pool = None
_pool_sig = None


def _get_pool():
    global _pool, _pool_sig
    sig = (tuple(settings.GROQ_API_KEYS), tuple(settings.NVIDIA_API_KEYS), settings.GROQ_MODEL, settings.NVIDIA_MODEL)
    if _pool is None or sig != _pool_sig:
        _pool, _pool_sig = Pool(), sig
    return _pool


def ai_configured():
    return bool(settings.GROQ_API_KEYS or settings.NVIDIA_API_KEYS)


def key_status():
    return _get_pool().status() if ai_configured() else []


def models_in_use():
    return [t['model'] for t in _get_pool().primaries] if ai_configured() else []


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
    'Output GitHub-flavored Markdown.'
)


# ---- Answer formats ----------------------------------------------------------------
# Groq's models support strict JSON-schema output. For models without it (NVIDIA's hosted
# Nemotron), the format is requested in the prompt and parsed here. A long README is asked
# for between tags rather than inside JSON, which avoids escaping mistakes.

def _format_instructions(output_model):
    if output_model is WrittenReadme:
        return ('\n\nAnswer in exactly this format and nothing else:\n'
                '<readme>\n(the complete README.md Markdown)\n</readme>\n'
                '<summary>\n- (one short bullet per change or part written)\n</summary>')
    return ('\n\nAnswer with only a JSON object (no code fences, no other text) that matches this JSON Schema:\n'
            + json.dumps(_strict_schema(output_model)))


THINK = re.compile(r'<think>.*?</think>', re.S | re.I)


def _parse_answer(output_model, text, strict):
    text = THINK.sub('', text or '').strip()
    if strict:
        return output_model.model_validate(json.loads(text))
    if output_model is WrittenReadme:
        m = re.search(r'<readme>\s*(.*?)\s*</readme>', text, re.S)
        if not m:
            raise ValueError('no <readme> block in the answer')
        s = re.search(r'<summary>(.*?)(?:</summary>|$)', text, re.S)
        bullets = [ln.strip().lstrip('-*• ').strip() for ln in (s.group(1).splitlines() if s else [])]
        md = re.sub(r'^```(?:markdown|md)?\s*\n(.*)\n```$', r'\1', m.group(1).strip(), flags=re.S)
        return WrittenReadme(readme_markdown=md, change_summary=[b for b in bullets if b] or ['README written.'])
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip())
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end < start:
        raise ValueError('no JSON object in the answer')
    return output_model.model_validate(json.loads(text[start:end + 1]))


# ---- Requests -------------------------------------------------------------------------

def _retry_after(exc, default=30.0):
    try:
        return float(exc.response.headers.get('retry-after', default))
    except (TypeError, ValueError, AttributeError):
        return default


def _error_text(exc):
    try:
        body = exc.response.json()
        err = body.get('error', body)
        if isinstance(err, dict):
            msg = err.get('message') or err.get('detail') or body
            return msg if isinstance(msg, str) else json.dumps(msg)
        return str(err)
    except Exception:  # noqa: BLE001 - best effort message extraction
        return str(exc)


def _error_code(exc):
    try:
        return exc.response.json()['error'].get('code') or ''
    except Exception:  # noqa: BLE001
        return ''


def _request_params(target, output_model, messages, max_tokens):
    model = target['model']
    params = dict(model=model, messages=messages)
    extra = {}
    if target['provider'] == 'groq':
        params['max_completion_tokens'] = max_tokens
        params['response_format'] = {'type': 'json_schema', 'json_schema': {
            'name': output_model.__name__, 'strict': target['strict'], 'schema': _strict_schema(output_model)}}
        if model.startswith('openai/gpt-oss'):
            params['reasoning_effort'] = settings.GROQ_REASONING_EFFORT
            extra['include_reasoning'] = False
        elif model.startswith('qwen/'):
            extra['reasoning_format'] = 'hidden'  # without this Qwen's thinking breaks JSON output
    else:  # nvidia
        params.update(max_tokens=max_tokens, temperature=settings.NVIDIA_TEMPERATURE, top_p=0.95, stream=False)
        if target.get('thinking_param', True):
            extra['chat_template_kwargs'] = {'enable_thinking': settings.NVIDIA_THINKING}
    if extra:
        params['extra_body'] = extra
    return params


def _send(target, output_model, prompt, max_tokens):
    """One attempt on one target. Returns the parsed answer, or raises a routing exception."""
    pool = _get_pool()
    user = prompt + ('' if target['strict'] else _format_instructions(output_model))
    messages = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}]
    params = _request_params(target, output_model, messages, max_tokens)
    try:
        raw = target['client'].chat.completions.with_raw_response.create(**params)
    except openai.RateLimitError as exc:
        pool.cool_down(target, _retry_after(exc, 30.0), 'rate limited')
        raise _Skip(f"{target['label']} / {target['model']}: {_error_text(exc)}", rate_limited=True) from exc
    except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
        pool.cool_down(target, 3600, 'key rejected', whole_key=True)
        raise _Skip(f"{target['label']} was rejected ({_error_text(exc)})") from exc
    except openai.APIStatusError as exc:
        msg, code = _error_text(exc), _error_code(exc)
        if exc.status_code == 413 or code == 'request_too_large' or 'too large' in msg.lower():
            raise _TooLarge(msg) from exc
        if (exc.status_code in (400, 422) and target['provider'] == 'nvidia' and target.get('thinking_param', True)
                and re.search(r'chat_template_kwargs|extra|additional|not permitted', msg, re.I)):
            target['thinking_param'] = False  # endpoint refuses the thinking switch: send without it
            return _send(target, output_model, prompt, max_tokens)
        if exc.status_code in (404,) or code in ('model_not_found', 'model_decommissioned'):
            pool.cool_down(target, 3600, 'model unavailable')
            raise _Skip(f"{target['model']}: {msg}") from exc
        if code == 'json_validate_failed':
            raise _Skip(f"{target['model']}: invalid JSON") from exc
        if exc.status_code in (400, 422):
            raise AIError(f"{target['label']} rejected the request: {msg}") from exc
        pool.cool_down(target, 15, f'HTTP {exc.status_code}')
        raise _Skip(f"{target['label']}: HTTP {exc.status_code} {msg}") from exc
    except (openai.APIConnectionError, openai.APITimeoutError) as exc:
        pool.cool_down(target, 15, 'connection problem')
        raise _Skip(f"Could not reach {target['provider']}: {exc}") from exc

    pool.record_success(target, raw.headers)
    response = raw.parse()
    choice = response.choices[0]
    if choice.finish_reason == 'length':
        raise _Skip(f"{target['model']}: answer cut off (max tokens)", cut_off=True)
    try:
        return _parse_answer(output_model, choice.message.content, target['strict'])
    except (ValueError, ValidationError) as exc:
        raise _Skip(f"{target['model']} returned an answer in the wrong format: {exc}") from exc


class _Skip(Exception):
    """This target can't serve the request right now: move on to the next one."""

    def __init__(self, detail, rate_limited=False, cut_off=False):
        super().__init__(detail)
        self.rate_limited, self.cut_off = rate_limited, cut_off


def _call(output_model, build_prompt, kind):
    """Runs a prompt through the pool. Returns (parsed_output, model_used)."""
    pool = _get_pool()
    sizes = {}
    errors = []
    for _round in range(3):
        limited = False
        for target in pool.order():
            if target['cooldown_until'] > time.time():
                continue
            tid = id(target)
            sizes.setdefault(tid, target['context_chars'])
            max_tokens = target['max_tokens'] if kind == 'readme' else min(target['max_tokens'], 4000)
            for _ in range(4):
                prompt = build_prompt(sizes[tid])
                try:
                    return _send(target, output_model, prompt, max_tokens), target['model']
                except _TooLarge as exc:
                    errors.append(f"{target['model']}: {exc}")
                    sizes[tid] = int(min(sizes[tid], len(prompt)) * 0.6)
                    if sizes[tid] < 3000:
                        break
                except _Skip as exc:
                    errors.append(str(exc))
                    limited = limited or exc.rate_limited
                    break
        if not limited:
            break  # nothing was rate limited, so waiting would not help
        wait = pool.wait_time()
        if wait > settings.AI_MAX_WAIT:
            break
        time.sleep(wait + 0.5)  # everything is cooling down: wait for the first target to free up

    if any('rate limit' in e.lower() or 'tokens per minute' in e.lower() for e in errors[-3:]):
        raise AIError('Every AI provider is rate limited right now. Wait a minute and try again.')
    if any('cut off' in e for e in errors[-2:]):
        raise AIError('The answer was cut off. Raise GROQ_MAX_TOKENS / NVIDIA_MAX_TOKENS in .env, or choose fewer sections.')
    detail = errors[-1] if errors else 'no AI provider available'
    if 'too large' in detail.lower():
        raise AIError('The repository is too large for the per-minute token limit, even after trimming. '
                      'Lower GROQ_CONTEXT_CHARS in .env or add an NVIDIA key.')
    raise AIError(f'The AI request failed: {detail}')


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
        piece = f'<file path="{path}">\n{_clip(text, min(len(text), remaining - 60, max(4000, budget // 8)))}\n</file>'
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
    if is_profile(context):
        return _analyze_profile(context, original_readme, template_key, sections, instructions)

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
    return _call(RepoAnalysis, prompt, 'analysis')


def generate(context, original_readme, template_key, sections, instructions, analysis, answers):
    answered = {k: v for k, v in answers.items() if v.strip()}
    if is_profile(context):
        return _generate_profile(context, original_readme, template_key, sections, instructions, analysis, answered)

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
    return _call(WrittenReadme, prompt, 'readme')


def refine(context, current_readme, template_key, change_request):
    t = TEMPLATES[template_key]
    profile = is_profile(context)

    def prompt(budget):
        # The README being edited is never trimmed; only the repo snapshot shrinks.
        room = max(2000, budget - len(current_readme))
        snap = profile_snapshot(context, None, room) if profile else repo_snapshot(context, None, room)
        return (
            f'{snap}\n\n'
            + (f'{_profile_rules(context)}\n\n' if profile else '')
            + f"<template name=\"{t['name']}\">{t['guidance']}</template>\n\n"
            f'<readme_to_edit>\n{current_readme}\n</readme_to_edit>\n\n'
            f'<change_request>{change_request}</change_request>\n\n'
            'Apply the change request to the README above. Change only what the request asks for (plus '
            'anything needed to keep the document consistent) and keep everything else as it is. '
            'Return the full updated Markdown and a short list of the changes you made.'
        )
    result, model = _call(WrittenReadme, prompt, 'readme')
    if profile:
        evidence = _evidence(context, current_readme, change_request)
        result.readme_markdown = clean_profile_readme(result.readme_markdown, _login(context), evidence)
    return result, model


# ---- Profile READMEs ---------------------------------------------------------------------
# github.com/<user>/<user> is shown at the top of the user's GitHub profile. It is about a
# person, so it needs different context (their profile and projects), different rules
# (first person, no install/license/contributing) and different questions.

def is_profile(context):
    return context.get('kind') in ('profile', 'org_profile')


def _login(context):
    return (context.get('profile') or {}).get('login') or context['full_name'].split('/')[0]


def profile_snapshot(context, original_readme=None, budget=16000):
    p = context.get('profile') or {}
    facts = {k: v for k, v in p.items() if v not in ('', None, 0) and k != 'type'}
    org = context.get('kind') == 'org_profile'
    parts = [
        f"<{'organization' if org else 'person'}>\n{json.dumps(facts, ensure_ascii=False, indent=1)}\n"
        f"</{'organization' if org else 'person'}>",
        '<languages_used note="number of their own repositories per main language">'
        f"{json.dumps(context.get('language_usage', {}))}</languages_used>",
    ]
    if original_readme is not None:
        # The current profile README is the richest source of facts about the person.
        parts.append('<current_profile_readme>\n'
                     + (_clip(original_readme, int(budget * 0.45)) if original_readme else '(empty)')
                     + '\n</current_profile_readme>')
    remaining = budget - sum(len(x) for x in parts)
    repos = []
    for r in context.get('top_repos', []):
        line = json.dumps({k: v for k, v in r.items() if v not in ('', None, [], 0)}, ensure_ascii=False)
        if remaining - len(line) < 200:
            break
        repos.append(line)
        remaining -= len(line)
    parts.insert(2, '<their_repositories note="most notable first; readme_excerpt is the start of each repo\'s README">\n'
                 + ('\n'.join(repos) or '(no public repositories)') + '\n</their_repositories>')
    return '\n\n'.join(parts)


SUMMARY_CARDS = 'https://github-profile-summary-cards.vercel.app/api/cards'


def _widgets(login):
    """Known-good widget URLs. The model must use these instead of inventing image URLs."""
    cards = SUMMARY_CARDS
    return f'''<widgets note="the only image services you may use; keep the username exactly {login}">
Stats card (light/dark aware):
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="{cards}/stats?username={login}&theme=github_dark">
  <img alt="GitHub stats" src="{cards}/stats?username={login}&theme=github">
</picture>
Top languages card (same <picture> pattern): {cards}/repos-per-language?username={login}&theme=github  (dark: &theme=github_dark)
Most-used languages by commits: {cards}/most-commit-language?username={login}&theme=github  (dark: &theme=github_dark)
Streak card: https://streak-stats.demolab.com?user={login}&hide_border=true  (dark: add &theme=dark)
Skill icons row: https://skillicons.dev/icons?i=<comma-separated ids>&perline=8  (ids: {', '.join(sorted(SKILL_ICON_IDS))})
  For skills with no id above, use a shields.io badge: https://img.shields.io/badge/<Name>-<hexcolor>?style=flat&logo=<simpleicons-slug>&logoColor=white
Typing header: https://readme-typing-svg.demolab.com?font=Fira+Code&size=22&pause=1000&center=true&vCenter=true&width=600&lines=<Line+one>;<Line+two>
Visitor counter: https://komarev.com/ghpvc/?username={login}&style=flat-square
Social badges: https://img.shields.io/badge/<Network>-<hexcolor>?style=for-the-badge&logo=<simpleicons-slug>&logoColor=white
</widgets>'''


def _profile_rules(context):
    login = _login(context)
    org = context.get('kind') == 'org_profile'
    who = 'an organization' if org else 'a person'
    return f'''<profile_readme_rules>
This is the GitHub profile README of {who} ({login}). GitHub shows it at the top of
https://github.com/{login}. It is NOT a software project, so:
- Write about {"the organization (we/our)" if org else "the person in the first person (I/my)"}, not about "this repository".
- Never include installation, usage, project structure, contributing, license, clone commands, a table of
  contents, or badges about this repository (stars, forks, last commit, license).
- Use only facts from <person>, <their_repositories>, <current_profile_readme> and the user's answers. Never
  invent employers, degrees, universities, grades, awards, years of experience, follower counts, links,
  usernames or email addresses. Keep every real link, handle and email from the current README exactly.
- Featured projects: choose from <their_repositories> with their real names and URLs; describe each from its
  readme_excerpt/description in one short line. Leave out repos whose description and readme_excerpt are
  empty or only repeat the name: never guess what a repo does from its name.
- Include only the requested sections. No extra widgets: no visitor counter unless "Profile visitor counter"
  is requested, no stats cards unless "GitHub stats cards" is requested.
- If a requested section has no supporting facts (for example an unanswered "currently working on"), base
  it only on clearly stated facts or leave it out.
- Skills: list only skills evidenced by the current README, the repositories or the answers.
- Visitors skim for seconds: short lines, scannable sections, strongest information first.
- Images only from <widgets>, with the username exactly {login}.
</profile_readme_rules>

{_widgets(login)}'''


def _analyze_profile(context, original_readme, template_key, sections, instructions):
    def prompt(budget):
        return (
            f'{profile_snapshot(context, original_readme, budget)}\n\n'
            f'{_profile_rules(context)}\n\n'
            f'{_style_block(template_key, sections, instructions)}\n\n'
            'Analyze this GitHub profile so its README can be rewritten in the template above. Fill the fields '
            'like this: project_summary = who this person is and what they focus on (1–2 sentences); '
            'project_type = "GitHub profile README"; tech_stack = skills evidenced by the README and repositories; '
            'key_features = the strongest facts to highlight (role, research, notable projects, interests); '
            'setup_steps = [] (always empty).\n'
            'Then list questions for the person: only information the requested sections need that is NOT '
            'already in the snapshot. Good questions: their current role or study programme and year, what they '
            'are building or learning right now, what opportunities they are open to, a portfolio or LinkedIn '
            'link if none is known, a fun fact. Never ask about a license, installation, usage, screenshots, a '
            'project name or anything already answered by the current README. At most 5 questions, most '
            'valuable first; an empty list is fine.'
        )
    return _call(RepoAnalysis, prompt, 'analysis')


def _generate_profile(context, original_readme, template_key, sections, instructions, analysis, answered):
    def prompt(budget):
        return (
            f'{profile_snapshot(context, original_readme, budget)}\n\n'
            f'<analysis>{json.dumps(analysis, ensure_ascii=False)}</analysis>\n\n'
            f'<user_answers>{json.dumps(answered, ensure_ascii=False) if answered else "(none)"}</user_answers>\n\n'
            f'{_profile_rules(context)}\n\n'
            f'{_style_block(template_key, sections, instructions)}\n\n'
            'Write the complete profile README.md in the template style above, covering the requested '
            'sections and nothing project-like. Keep every true fact, link and contact from the current profile '
            'README unless the user asked otherwise. Skipped questions are left out, never guessed. '
            'Return the Markdown and a short summary of what you wrote.'
        )
    result, model = _call(WrittenReadme, prompt, 'readme')
    evidence = _evidence(context, original_readme, ' '.join(answered.values()), instructions)
    result.readme_markdown = clean_profile_readme(result.readme_markdown, _login(context), evidence, sections)
    return result, model


# Icon ids that exist on skillicons.dev (a wrong id renders as a broken image).
SKILL_ICON_IDS = {
    'ableton', 'activitypub', 'actix', 'adonis', 'ae', 'aiscript', 'alpinejs', 'anaconda', 'androidstudio',
    'angular', 'ansible', 'apollo', 'apple', 'appwrite', 'arch', 'arduino', 'astro', 'atom', 'au', 'autocad',
    'aws', 'azul', 'azure', 'babel', 'bash', 'bevy', 'bitbucket', 'blender', 'bootstrap', 'bsd', 'bun', 'c',
    'cassandra', 'clion', 'clojure', 'cloudflare', 'cmake', 'codepen', 'coffeescript', 'cpp', 'crystal', 'cs',
    'css', 'cypress', 'd3', 'dart', 'debian', 'deno', 'devto', 'discord', 'discordbots', 'discordjs', 'django',
    'docker', 'dotnet', 'dynamodb', 'eclipse', 'elasticsearch', 'electron', 'elixir', 'elysia', 'emacs',
    'ember', 'emotion', 'express', 'fastapi', 'fediverse', 'figma', 'firebase', 'flask', 'flutter', 'forth',
    'fortran', 'gamemakerstudio', 'gatsby', 'gcp', 'gherkin', 'git', 'github', 'githubactions', 'gitlab',
    'gmail', 'go', 'gradle', 'grafana', 'graphql', 'gtk', 'gulp', 'haskell', 'haxe', 'haxeflixel', 'heroku',
    'hibernate', 'html', 'htmx', 'idea', 'ai', 'instagram', 'ipfs', 'java', 'jenkins', 'jest', 'jquery',
    'js', 'julia', 'kafka', 'kali', 'kotlin', 'ktor', 'kubernetes', 'laravel', 'latex', 'less',
    'linkedin', 'linux', 'lit', 'lua', 'md', 'mastodon', 'materialui', 'matlab', 'maven', 'mint', 'misskey',
    'mongodb', 'mysql', 'neovim', 'nestjs', 'netlify', 'nextjs', 'nginx', 'nim', 'nix', 'nodejs', 'notion',
    'npm', 'nuxtjs', 'obsidian', 'ocaml', 'octave', 'opencv', 'openshift', 'openstack', 'p5js', 'perl', 'ps',
    'php', 'phpstorm', 'pinia', 'pkl', 'plan9', 'planetscale', 'pnpm', 'postgres', 'postman', 'powershell',
    'pr', 'prisma', 'processing', 'prometheus', 'pug', 'pycharm', 'py', 'pytorch', 'qt', 'r', 'rabbitmq',
    'rails', 'raspberrypi', 'react', 'reactivex', 'redhat', 'redis', 'redux', 'regex', 'remix', 'replit',
    'rider', 'robloxstudio', 'rocket', 'rollupjs', 'ros', 'ruby', 'rust', 'sass', 'scala', 'scikitlearn',
    'selenium', 'sentry', 'sequelize', 'sketchup', 'solidity', 'solidjs', 'spring', 'sqlite', 'stackoverflow',
    'styledcomponents', 'sublime', 'supabase', 'svelte', 'svg', 'swift', 'symfony', 'tailwind', 'tauri',
    'tensorflow', 'terraform', 'threejs', 'twitter', 'ts', 'ubuntu', 'unity', 'unreal', 'v', 'vala', 'vercel',
    'vim', 'visualstudio', 'vite', 'vitest', 'vscode', 'vscodium', 'vue', 'vuetify', 'wasm', 'webflow',
    'webpack', 'webstorm', 'windicss', 'windows', 'wordpress', 'workers', 'xd', 'yarn', 'yew', 'zig',
}
# Names models often use instead of the real ids.
SKILL_ICON_ALIASES = {
    'python': 'py', 'javascript': 'js', 'typescript': 'ts', 'csharp': 'cs', 'c#': 'cs', 'c++': 'cpp',
    'postgresql': 'postgres', 'sklearn': 'scikitlearn', 'scikit-learn': 'scikitlearn', 'node': 'nodejs',
    'next': 'nextjs', 'tailwindcss': 'tailwind', 'k8s': 'kubernetes', 'golang': 'go', 'mongo': 'mongodb',
    'githubaction': 'githubactions', 'gcloud': 'gcp', 'markdown': 'md',
    'photoshop': 'ps', 'illustrator': 'ai', 'intellij': 'idea', 'vs': 'visualstudio', 'mui': 'materialui',
}


# Words to look for when checking that a skill icon is backed by evidence.
SKILL_ICON_TERMS = {
    'py': r'python', 'js': r'javascript|\bjs\b|node', 'ts': r'typescript', 'cs': r'c#|csharp|\.net', 'cpp': r'c\+\+|cpp',
    'postgres': r'postgres', 'scikitlearn': r'scikit|sklearn', 'nodejs': r'node\.?js|\bnode\b', 'nextjs': r'next\.?js',
    'tailwind': r'tailwind', 'md': r'markdown', 'vscode': r'vs ?code|visual studio code', 'gcp': r'google cloud|\bgcp\b',
    'idea': r'intellij', 'ps': r'photoshop', 'ai': r'illustrator', 'githubactions': r'github actions|\.github/workflows',
    'materialui': r'material[ -]?ui|\bmui\b', 'c': r'(?<![\w#+])C(?![\w#+])', 'r': r'(?<![\w])R(?![\w])',
    'go': r'golang|\bGo\b', 'v': r'vlang', 'raspberrypi': r'raspberry', 'androidstudio': r'android studio',
    'visualstudio': r'visual studio(?! code)', 'dotnet': r'\.net|dotnet', 'threejs': r'three\.?js', 'd3': r'\bd3',
    'p5js': r'p5\.?js', 'mongodb': r'mongo', 'sqlite': r'sqlite', 'mysql': r'mysql', 'redis': r'redis',
}
CASE_SENSITIVE_TERMS = {'c', 'r', 'go'}


def _evidence(context, readme='', *extra):
    """All text that may justify a skill: the README, the person's repos and the user's own words."""
    parts = [readme or '', ' '.join(extra)]
    for r in context.get('top_repos', []):
        parts += [r.get('name', ''), r.get('description', ''), r.get('readme_excerpt', ''), r.get('language', ''),
                  ' '.join(r.get('topics', []))]
    parts += list(context.get('language_usage', {}))
    return '\n'.join(parts)


def _icon_backed(icon, evidence):
    if icon in ('git', 'github'):
        return True  # it's a GitHub profile
    pattern = SKILL_ICON_TERMS.get(icon, re.escape(icon))
    flags = 0 if icon in CASE_SENSITIVE_TERMS else re.I
    return re.search(pattern, evidence, flags) is not None


def clean_profile_readme(md, login, evidence=None, sections=None):
    """Deterministic fixes the model can't be trusted with: valid skill-icon ids backed by
    evidence, the right username in every widget, and no widgets for sections not asked for."""
    def valid_ids(raw_ids):
        ids = []
        for raw in raw_ids.split(','):
            i = SKILL_ICON_ALIASES.get(raw.strip().lower(), raw.strip().lower())
            if i in SKILL_ICON_IDS and i not in ids and (evidence is None or _icon_backed(i, evidence)):
                ids.append(i)
        return ids

    def badge(name):
        slug = re.sub(r'[^a-z0-9]', '', name.lower())
        label = name.replace('-', '--').replace('_', '__').replace(' ', '%20')
        return f'![{name}](https://img.shields.io/badge/{label}-555?style=flat&logo={slug}&logoColor=white)'

    def fix_image(alt, url, whole):
        m = re.search(r'icons\?i=([^&"\')\s]*)', url)
        ids = valid_ids(m.group(1)) if m else []
        # One icon labelled as a different skill (e.g. alt "Streamlit" on the GitHub icon): trust the label.
        name = re.sub(r'[^a-z0-9]', '', (alt or '').lower())
        if len(ids) == 1 and name and name not in ('skills', 'skillicons', 'techstack', 'myskills', 'icon') \
                and SKILL_ICON_ALIASES.get(name, name) != ids[0] and ids[0] not in name:
            ids = []
        if ids:
            return whole.replace(m.group(0), 'icons?i=' + ','.join(ids))
        # No valid icon id (e.g. Pandas): keep the skill as a badge if it's backed by evidence.
        alt = (alt or '').strip()
        if alt and alt.lower() not in ('skills', 'skill icons', 'tech stack', 'my skills') and (
                evidence is None or re.search(re.escape(alt), evidence, re.I)):
            return badge(alt)
        return ''

    md = re.sub(r'!\[([^\]]*)\]\((https://skillicons\.dev/icons\?[^)\s]*)\)',
                lambda m: fix_image(m.group(1), m.group(2), m.group(0)), md)
    md = re.sub(r'<img\b[^>]*\bsrc=["\'](https://skillicons\.dev/icons\?[^"\']*)["\'][^>]*>',
                lambda m: fix_image((re.search(r'\balt=["\']([^"\']*)', m.group(0)) or [None, ''])[1],
                                    m.group(1), m.group(0)), md)
    # github-readme-stats.vercel.app is unreliable (503s); models still reach for it from habit.
    def to_summary_cards(m):
        dark = re.search(r'theme=[^&"\')\s]*(dark|night|radical|dracula)', m.group(0), re.I)
        card = 'repos-per-language' if m.group(1) else 'stats'
        return f'{SUMMARY_CARDS}/{card}?username={login}&theme={"github_dark" if dark else "github"}'
    md = re.sub(r'https://github-readme-stats\.vercel\.app/api(/top-langs)?/?\?[^"\')\s]*', to_summary_cards, md)
    md = re.sub(r'(github-profile-summary-cards\.vercel\.app/api/cards/[a-z-]+\?(?:[^"\')\s]*&)?username=)[^&"\')\s]+',
                rf'\g<1>{login}', md)
    md = re.sub(r'(streak-stats\.demolab\.com/?\?(?:[^"\')\s]*&)?user=)[^&"\')\s]+', rf'\g<1>{login}', md)
    md = re.sub(r'(komarev\.com/ghpvc/\?(?:[^"\')\s]*&)?username=)[^&"\')\s]+', rf'\g<1>{login}', md)
    if sections is not None and 'visitor_counter' not in sections:
        md = re.sub(r'!\[[^\]]*\]\([^)]*komarev\.com[^)]*\)|<img[^>]*komarev\.com[^>]*>', '', md)
    return re.sub(r'\n{3,}', '\n\n', md).strip() + '\n'
