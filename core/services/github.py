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
        # An organization's profile README lives at .github/profile/README.md
        path = f'/repos/{owner}/{name}/contents/profile/README.md' if name == '.github' else f'/repos/{owner}/{name}/readme'
        rj = _get(s, path)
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
        'kind': repo_kind(meta),
    }
    if context['kind'] in ('profile', 'org_profile'):
        context.update(fetch_person(s, meta['owner']['login'], meta['name']))
    return meta, readme, readme_path, context


# ---- Profile READMEs ---------------------------------------------------------------
# A repo named exactly like its owner (user/user) is a *profile README*: GitHub shows it
# at the top of github.com/user. It describes the person, not a project, so the useful
# context is the person's profile and their other repositories.

def repo_kind(meta):
    owner, name = meta['owner']['login'], meta['name']
    if name.lower() == owner.lower():
        return 'profile'
    if name == '.github' and meta['owner'].get('type') == 'Organization':
        return 'org_profile'
    if name.lower() == f'{owner}.github.io'.lower():
        return 'pages'
    return 'project'


def fetch_person(session, login, profile_repo_name):
    user = _get(session, f'/users/{login}')
    repos = []
    try:
        for page in (1, 2):
            batch = _get(session, f'/users/{login}/repos', per_page=100, page=page, sort='pushed')
            repos += batch
            if len(batch) < 100:
                break
    except GitHubError:
        pass
    own = [r for r in repos if not r.get('fork') and not r.get('archived') and r['name'] != profile_repo_name
           and r['name'] != '.github']
    # Most notable first: stars, then whether it has a description, then recent activity.
    own.sort(key=lambda r: (r.get('stargazers_count', 0), bool(r.get('description')), r.get('pushed_at') or ''),
             reverse=True)
    top = [{'name': r['name'], 'url': r['html_url'], 'description': r.get('description') or '',
            'language': r.get('language') or '', 'stars': r.get('stargazers_count', 0),
            'topics': r.get('topics', [])[:6], 'homepage': r.get('homepage') or '',
            'updated': (r.get('pushed_at') or '')[:10]} for r in own[:10]]
    # Repo descriptions are often empty: the start of each top repo's README says what it is.
    for item in top[:6]:
        try:
            text = _decode(_get(session, f"/repos/{login}/{item['name']}/readme"))
        except GitHubError:
            continue
        item['readme_excerpt'] = _readme_excerpt(text)
    usage = {}
    for r in own:
        if r.get('language'):
            usage[r['language']] = usage.get(r['language'], 0) + 1
    return {
        'profile': {
            'login': user.get('login'), 'name': user.get('name') or '', 'bio': user.get('bio') or '',
            'company': user.get('company') or '', 'location': user.get('location') or '',
            'blog': user.get('blog') or '', 'twitter': user.get('twitter_username') or '',
            'email': user.get('email') or '', 'hireable': user.get('hireable'),
            'followers': user.get('followers', 0), 'public_repos': user.get('public_repos', 0),
            'joined': (user.get('created_at') or '')[:10], 'type': user.get('type', 'User'),
        },
        'top_repos': top,
        'language_usage': dict(sorted(usage.items(), key=lambda kv: -kv[1])),
    }


def _readme_excerpt(md, limit=500):
    """Plain-text start of a README: drop badges, images, HTML and code blocks."""
    md = re.sub(r'```.*?```', ' ', md, flags=re.S)
    md = re.sub(r'<[^>]+>', ' ', md)
    md = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', md)           # images and badges
    md = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', md)          # links -> text
    lines = [ln.strip(' #>*-') for ln in md.splitlines()]
    text = ' '.join(ln for ln in lines if ln and not ln.startswith('|'))
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:limit] + ('…' if len(text) > limit else '')
