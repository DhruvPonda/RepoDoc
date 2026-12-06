"""Talks to the GitHub REST API: list repos, read README, tree and key files."""
import base64
import re

import requests
from django.conf import settings

API = 'https://api.github.com'
TIMEOUT = 20

# Files that tell us the most about how a project is built and run.
KEY_FILES = [
    'package.json', 'requirements.txt', 'pyproject.toml', 'setup.py', 'setup.cfg', 'Pipfile',
    'manage.py', 'Cargo.toml', 'go.mod', 'pom.xml', 'build.gradle', 'build.gradle.kts',
    'composer.json', 'Gemfile', 'pubspec.yaml', 'CMakeLists.txt', 'Makefile', 'Dockerfile',
    'docker-compose.yml', 'docker-compose.yaml', 'compose.yaml', '.env.example', 'app.json',
    'vite.config.js', 'vite.config.ts', 'next.config.js', 'next.config.mjs', 'angular.json',
    'tsconfig.json', 'LICENSE', 'LICENSE.md', 'CONTRIBUTING.md',
]
ENTRY_HINTS = re.compile(
    r'(^|/)(main|app|index|server|cli|__main__|wsgi|settings|urls|views|models|routes|api)'
    r'\.(py|js|ts|tsx|jsx|go|rs|java|kt|rb|php|cs|dart|c|cpp)$', re.I)
SOURCE_EXT = re.compile(r'\.(py|js|ts|tsx|jsx|go|rs|java|kt|rb|php|cs|dart|c|cpp|h|swift|vue|svelte)$', re.I)
SKIP_DIRS =re.compile(r'(^|/)(node_modules|\.git|dist|build|vendor|venv|\.venv|__pycache__|\.next|target|migrations)(/|$)')
MAX_FILE_CHARS = 6000
MAX_TOTAL_CHARS = 60000
MAX_TREE_ENTRIES = 400


class GitHubError(Exception):
    pass


def _session():
    s = requests.Session()
    s.headers.update({'Accept': 'application/vnd.github+json', 'User-Agent': 'RepoDoc-Django'})
    if settings.GITHUB_TOKEN:
        s.headers['Authorization'] = f'Bearer {settings.GITHUB_TOKEN}'
    return s


def _get(session, path, **params):
    try:
        r = session.get(f'{API}{path}', params=params, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise GitHubError(f'Could not reach GitHub: {exc}') from exc
    if r.status_code == 404:
        raise GitHubError('Not found on GitHub. Check the name, or add a GITHUB_TOKEN for private repos.')
    if r.status_code == 403 and r.headers.get('X-RateLimit-Remaining') == '0':
        raise GitHubError('GitHub rate limit reached. Add a GITHUB_TOKEN to your .env file to raise it.')
    if r.status_code >= 400:
        raise GitHubError(f'GitHub returned {r.status_code}: {r.text[:200]}')
    return r.json()


def parse_input(text):
    """Accepts 'user', 'user/repo', or a github.com URL. Returns (owner, repo_or_None)."""
    text = (text or '').strip().rstrip('/')
    text = re.sub(r'\.git$', '', text)
    m = re.match(r'^(?:https?://)?(?:www\.)?github\.com/([^/\s]+)(?:/([^/\s#?]+))?', text, re.I)
    if m:
        return m.group(1), m.group(2)
    m = re.match(r'^@?([A-Za-z0-9-]+)(?:/([A-Za-z0-9._-]+))?$', text)
    if m:
        return m.group(1), m.group(2)
    raise GitHubError('Enter a GitHub username, "owner/repo", or a github.com link.')


def list_repos(username):
    s = _session()
    user = _get(s, f'/users/{username}')
    repos = []
    for page in range(1, 4):  # up to 300 repos
        batch = _get(s, f'/users/{username}/repos', per_page=100, page=page, sort='updated')
        repos.extend(batch)
        if len(batch) < 100:
            break
    return user, repos


def _decode(content_json):
    raw = base64.b64decode(content_json.get('content', ''))
    return raw.decode('utf-8', errors='replace')


def fetch_repo(owner, name):
    """Collect everything needed to show and analyze a repository."""
    s = _session()
    meta = _get(s, f'/repos/{owner}/{name}')
    branch = meta.get('default_branch') or 'main'

    readme, readme_path = '', ''
    try:
        rj = _get(s, f'/repos/{owner}/{name}/readme')
        readme, readme_path = _decode(rj), rj.get('path', 'README.md')
    except GitHubError:
        pass

    try:
        languages = _get(s, f'/repos/{owner}/{name}/languages')
    except GitHubError:
        languages = {}

    tree_paths, truncated = [], False
    try:
        tree = _get(s, f'/repos/{owner}/{name}/git/trees/{branch}', recursive=1)
        truncated = tree.get('truncated', False)
        tree_paths = [t['path'] + ('/' if t['type'] == 'tree' else '') for t in tree.get('tree', [])
                      if not SKIP_DIRS.search(t['path'])]
    except GitHubError:
        pass  # empty repos have no tree

    files_only = [p for p in tree_paths if not p.endswith('/')]
    wanted = [p for p in files_only if p.split('/')[-1] in KEY_FILES and p.count('/') <= 2]
    wanted += [p for p in files_only if ENTRY_HINTS.search(p) and p.count('/') <= 3 and p not in wanted]
    # Package entry points (src/pkg/__init__.py, lib/index.ts ...) and, for small repos, other shallow source files.
    wanted += [p for p in files_only if re.search(r'(^|/)(__init__\.py|index\.(js|ts)|lib\.rs|mod\.rs)$', p)
               and p.count('/') <= 2 and p not in wanted and not re.search(r'(^|/)tests?/', p)]
    if len(wanted) < 10:
        extra = [p for p in files_only if SOURCE_EXT.search(p) and p.count('/') <= 2 and p not in wanted
                 and not re.search(r'(^|/)(tests?|docs?|examples?|\.github)/', p)]
        wanted += extra[:10 - len(wanted)]

    key_files, total = {}, 0
    for path in sorted(wanted, key=lambda p: (p.count('/'), p))[:25]:
        if total >= MAX_TOTAL_CHARS:
            break
        try:
            text = _decode(_get(s, f'/repos/{owner}/{name}/contents/{path}', ref=branch))
        except GitHubError:
            continue
        if len(text) > MAX_FILE_CHARS:
            text = text[:MAX_FILE_CHARS] + f'\n... [excerpt: first {MAX_FILE_CHARS} of {len(text)} characters]'
        key_files[path] = text
        total += len(text)

    license_name = (meta.get('license') or {}).get('spdx_id') or ''
    context = {
        'full_name': meta['full_name'],
        'description': meta.get('description') or '',
        'homepage': meta.get('homepage') or '',
        'topics': meta.get('topics', []),
        'license': '' if license_name == 'NOASSERTION' else license_name,
        'default_branch': branch,
        'stars': meta.get('stargazers_count', 0),
        'forks': meta.get('forks_count', 0),
        'open_issues': meta.get('open_issues_count', 0),
        'created_at': meta.get('created_at', ''),
        'pushed_at': meta.get('pushed_at', ''),
        'languages': languages,
        'tree': tree_paths[:MAX_TREE_ENTRIES],
        'tree_total': len(tree_paths),
        'tree_truncated': truncated or len(tree_paths) > MAX_TREE_ENTRIES,
        'key_files': key_files,
        'html_url': meta.get('html_url', ''),
    }
    return meta, readme, readme_path, context
