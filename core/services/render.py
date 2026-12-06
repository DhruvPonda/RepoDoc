"""Markdown -> safe HTML, and line diffs between two README versions."""
import difflib
import re
from functools import lru_cache

import markdown
import nh3
from pygments.formatters import HtmlFormatter

ALLOWED_TAGS = {
    'a', 'abbr', 'b', 'blockquote', 'br', 'code', 'dd', 'del', 'details', 'div', 'dl', 'dt', 'em',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr', 'i', 'img', 'input', 'kbd', 'li', 'ol', 'p', 'picture',
    'pre', 's', 'source', 'span', 'strong', 'sub', 'summary', 'sup', 'table', 'tbody', 'td', 'th',
    'thead', 'tr', 'ul', 'center', 'mark',
}
ALLOWED_ATTRS = {
    '*': {'align', 'class', 'id', 'title'},
    'a': {'href', 'name'},
    'img': {'src', 'alt', 'width', 'height'},
    'source': {'srcset', 'media'},
    'input': {'type', 'checked', 'disabled'},
    'td': {'colspan', 'rowspan'}, 'th': {'colspan', 'rowspan'},
}


def _absolutize(md_text, repo_full_name, branch):
    """Relative image/link paths in a README point into the repo; make them absolute."""
    if not repo_full_name:
        return md_text
    raw = f'https://raw.githubusercontent.com/{repo_full_name}/{branch}/'
    blob = f'https://github.com/{repo_full_name}/blob/{branch}/'

    def fix(url, base):
        if re.match(r'^(https?:|mailto:|#|data:|//)', url):
            return url
        return base + url.lstrip('./')

    md_text = re.sub(r'!\[([^\]]*)\]\(([^)\s]+)', lambda m: f'![{m.group(1)}]({fix(m.group(2), raw)}', md_text)
    md_text = re.sub(r'(?<!!)\[([^\]]*)\]\(([^)\s]+)', lambda m: f'[{m.group(1)}]({fix(m.group(2), blob)}', md_text)
    md_text = re.sub(r'(<img[^>]*\ssrc=["\'])([^"\']+)', lambda m: m.group(1) + fix(m.group(2), raw), md_text)
    return md_text


ALERT = re.compile(r'<blockquote>\s*<p>(?:<strong>)?\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](?:</strong>)?\s*', re.I)


def render_markdown(md_text, repo_full_name='', branch='main'):
    md_text = _absolutize(md_text or '', repo_full_name, branch)
    # Mermaid blocks: show them as diagrams in the browser rather than highlighted code.
    md_text = re.sub(r'```mermaid\n(.*?)```', lambda m: '<pre class="mermaid">' + m.group(1)
                     .replace('<', '&lt;').replace('>', '&gt;') + '</pre>', md_text, flags=re.S)
    # GitHub renders Markdown inside block HTML like <div align="center">; tell Python-Markdown to do the same.
    md_text = re.sub(r'<(div|details|center|p)((?:\s(?![^>]*markdown=)[^>]*)?)>',
                     r'<\1\2 markdown="1">', md_text)
    html = markdown.markdown(
        md_text,
        extensions=['extra', 'sane_lists', 'toc', 'codehilite'],
        extension_configs={'codehilite': {'guess_lang': False, 'css_class': 'highlight'},
                           'toc': {'permalink': False}},
    )
    html = re.sub(r'<li>\[ \]', '<li class="task"><input type="checkbox" disabled> ', html)
    html = re.sub(r'<li>\[[xX]\]', '<li class="task"><input type="checkbox" checked disabled> ', html)
    html = ALERT.sub(lambda m: f'<blockquote class="alert alert-{m.group(1).lower()}"><p>'
                               f'<strong class="alert-title">{m.group(1).title()}</strong><br>', html)
    return nh3.clean(html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS,
                     url_schemes={'http', 'https', 'mailto'}, link_rel='noopener noreferrer')


def side_by_side_diff(old, new):
    """Rows for a two-column diff: each row has left/right line numbers, text and a kind."""
    a, b = (old or '').splitlines(), (new or '').splitlines()
    rows, added, removed = [], 0, 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == 'equal':
            for k in range(i2 - i1):
                rows.append({'kind': 'equal', 'ln': i1 + k + 1, 'left': a[i1 + k], 'rn': j1 + k + 1, 'right': b[j1 + k]})
            continue
        left, right = a[i1:i2], b[j1:j2]
        removed += len(left)
        added += len(right)
        for k in range(max(len(left), len(right))):
            l = left[k] if k < len(left) else None
            r = right[k] if k < len(right) else None
            row = {'kind': 'change' if l is not None and r is not None else ('delete' if r is None else 'insert'),
                   'ln': i1 + k + 1 if l is not None else '', 'left': l if l is not None else '',
                   'rn': j1 + k + 1 if r is not None else '', 'right': r if r is not None else ''}
            if row['kind'] == 'change':
                row['left_html'], row['right_html'] = _inline_diff(l, r)
            rows.append(row)
    return rows, {'added': added, 'removed': removed, 'unchanged': sum(1 for r in rows if r['kind'] == 'equal')}


def _esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _inline_diff(l, r):
    """Highlight the changed words inside a changed line."""
    lt, rt = re.split(r'(\s+)', l), re.split(r'(\s+)', r)
    lo, ro = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, lt, rt, autojunk=False).get_opcodes():
        ls, rs = _esc(''.join(lt[i1:i2])), _esc(''.join(rt[j1:j2]))
        if tag == 'equal':
            lo.append(ls); ro.append(rs)
        else:
            if ls: lo.append(f'<del>{ls}</del>')
            if rs: ro.append(f'<ins>{rs}</ins>')
    return ''.join(lo), ''.join(ro)


def collapse_equal(rows, context=3):
    """Hide long runs of unchanged lines, keeping `context` lines around each change."""
    keep = [False] * len(rows)
    for i, r in enumerate(rows):
        if r['kind'] != 'equal':
            for j in range(max(0, i - context), min(len(rows), i + context + 1)):
                keep[j] = True
    out, hidden = [], 0
    for i, r in enumerate(rows):
        if keep[i]:
            if hidden:
                out.append({'kind': 'skip', 'count': hidden})
                hidden = 0
            out.append(r)
        else:
            hidden += 1
    if hidden:
        out.append({'kind': 'skip', 'count': hidden})
    return out


def unified_rows(split_rows):
    """GitHub-style single-column diff built from the (collapsed) split rows: within each
    changed block, all removed lines come first, then all added lines."""
    out, dels, adds = [], [], []

    def flush():
        out.extend(dels)
        out.extend(adds)
        dels.clear()
        adds.clear()

    for r in split_rows:
        kind = r['kind']
        if kind in ('equal', 'skip'):
            flush()
            out.append({'kind': 'skip', 'count': r['count']} if kind == 'skip' else
                       {'kind': 'ctx', 'ln': r['ln'], 'rn': r['rn'], 'text': r['left']})
            continue
        if kind in ('change', 'delete'):
            dels.append({'kind': 'del', 'ln': r['ln'], 'rn': '', 'text': r['left'], 'html': r.get('left_html')})
        if kind in ('change', 'insert'):
            adds.append({'kind': 'add', 'ln': '', 'rn': r['rn'], 'text': r['right'], 'html': r.get('right_html')})
    flush()
    return out


PREVIEW_THEMES = {
    'github-light': ('GitHub Light', 'default'),
    'github-dark': ('GitHub Dark', 'github-dark'),
    'dracula': ('Dracula', 'dracula'),
    'nord': ('Nord', 'nord'),
    'solarized': ('Solarized Light', 'solarized-light'),
    'paper': ('Paper', 'friendly'),
    'terminal': ('Terminal', 'monokai'),
}


@lru_cache(maxsize=1)
def pygments_css():
    css = []
    for key, (_, style) in PREVIEW_THEMES.items():
        css.append(HtmlFormatter(style=style).get_style_defs(f'.md-theme-{key} .highlight'))
    return '\n'.join(css)


def fix_branch_links(md_text, repo_full_name, branch):
    """AI models like to assume a `main` (or `master`) branch. Point links into the repo
    at its real default branch so images and file links don't break."""
    if not md_text or not repo_full_name or not branch:
        return md_text
    name = re.escape(repo_full_name)
    wrong = '(?:main|master)' if branch not in ('main', 'master') else ('master' if branch == 'main' else 'main')
    md_text = re.sub(rf'(github\.com/{name}/(?:blob|tree|raw|commits|edit)/){wrong}(?=[/)\s"\']|$)',
                     rf'\g<1>{branch}', md_text, flags=re.I)
    md_text = re.sub(rf'(raw\.githubusercontent\.com/{name}/)(?:refs/heads/)?{wrong}/',
                     rf'\g<1>{branch}/', md_text, flags=re.I)
    return md_text
