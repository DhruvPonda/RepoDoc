from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Simple 16x16 line icons in the spirit of GitHub's UI.
ICONS = {
    'book': '<path d="M2 2.5A1.5 1.5 0 0 1 3.5 1H13v11H3.5A1.5 1.5 0 0 0 2 13.5zM2 13.5A1.5 1.5 0 0 0 3.5 15H13v-3"/>',
    'repo': '<path d="M3 1.5h9.5v10H4a1 1 0 0 0-1 1zM3 12.5a1.5 1.5 0 0 0 1.5 1.5H5M7 14h5.5v-2.5"/><path d="M5 14v1.5l1-.7 1 .7V14"/>',
    'star': '<path d="M8 1.5l1.95 4 4.4.6-3.2 3.05.78 4.35L8 11.4l-3.93 2.1.78-4.35L1.65 6.1l4.4-.6z"/>',
    'fork': '<circle cx="4" cy="3" r="1.5"/><circle cx="12" cy="3" r="1.5"/><circle cx="8" cy="13" r="1.5"/><path d="M4 4.5V6a1.5 1.5 0 0 0 1.5 1.5h5A1.5 1.5 0 0 0 12 6V4.5M8 7.5v4"/>',
    'law': '<path d="M8 1.5v13M3 14.5h10M2.5 4h11M4.5 4 2 9.5a2.5 2 0 0 0 5 0zM11.5 4 9 9.5a2.5 2 0 0 0 5 0z"/>',
    'eye': '<path d="M1 8s2.5-5 7-5 7 5 7 5-2.5 5-7 5-7-5-7-5z"/><circle cx="8" cy="8" r="2"/>',
    'code': '<path d="M5.5 4 1.5 8l4 4M10.5 4l4 4-4 4"/>',
    'diff': '<path d="M5 1.5v6M2 4.5h6M2 12.5h6M10.5 2.5h3v11h-5"/>',
    'file': '<path d="M3 1.5h6.5l3.5 3.5v9.5H3zM9.5 1.5V5H13"/>',
    'download': '<path d="M8 1.5v9M4.5 7 8 10.5 11.5 7M2 12.5v2h12v-2"/>',
    'copy': '<rect x="5.5" y="5.5" width="9" height="9" rx="1.5"/><path d="M10.5 5.5v-3a1 1 0 0 0-1-1h-7a1 1 0 0 0-1 1v7a1 1 0 0 0 1 1h3"/>',
    'sync': '<path d="M13.5 6A5.75 5.75 0 0 0 3 4.5M2.5 10A5.75 5.75 0 0 0 13 11.5M3 1.5v3h3M13 14.5v-3h-3"/>',
    'link': '<path d="M9 2.5h4.5V7M13.5 2.5 7 9M11.5 9.5v4h-9v-9h4"/>',
    'sparkle': '<path d="M8 1.5 9.3 6.7 14.5 8 9.3 9.3 8 14.5 6.7 9.3 1.5 8l5.2-1.3z"/>',
    'comment': '<path d="M1.5 2.5h13v9H8l-3.5 3v-3h-3z"/>',
    'paintbrush': '<path d="M14.5 1.5 7.5 9l-1-1zM6 9.5a2.5 2.5 0 0 0-3 2.5c0 1-1 2-1.5 2.5H5a3 3 0 0 0 2.5-3.5"/>',
    'question': '<circle cx="8" cy="8" r="6.5"/><path d="M6.2 6.2a1.9 1.9 0 1 1 2.6 1.8c-.5.2-.8.6-.8 1.1V10M8 12v.5"/>',
    'note': '<rect x="2" y="1.5" width="12" height="13" rx="1.5"/><path d="M5 5h6M5 8h6M5 11h3"/>',
    'trash': '<path d="M2.5 4h11M6 4V2.5h4V4M4 4l.7 10.5h6.6L12 4M6.5 6.5v5.5M9.5 6.5v5.5"/>',
    'sun': '<circle cx="8" cy="8" r="3"/><path d="M8 .5v2M8 13.5v2M.5 8h2M13.5 8h2M2.7 2.7l1.4 1.4M11.9 11.9l1.4 1.4M2.7 13.3l1.4-1.4M11.9 4.1l1.4-1.4"/>',
    'moon': '<path d="M13.5 9.5A6 6 0 0 1 6.5 2.5a6 6 0 1 0 7 7z"/>',
    'search': '<circle cx="7" cy="7" r="4.5"/><path d="m10.5 10.5 4 4"/>',
    'check': '<path d="m2.5 8.5 3.5 3.5 7.5-8"/>',
    'arrow-right': '<path d="M2 8h11.5M9 3.5 13.5 8 9 12.5"/>',
    'key': '<circle cx="5" cy="11" r="3"/><path d="m7.2 8.8 6.3-6.3M11 5l2 2M12.5 3.5l1.5 1.5"/>',
    'history': '<path d="M1.5 8A6.5 6.5 0 1 0 3.5 3.3M1.5 1.5v3h3M8 4.5V8l2.5 1.5"/>',
}

LANG_COLORS = {
    'Python': '#3572A5', 'JavaScript': '#f1e05a', 'TypeScript': '#3178c6', 'HTML': '#e34c26',
    'CSS': '#663399', 'SCSS': '#c6538c', 'Java': '#b07219', 'Go': '#00ADD8', 'Rust': '#dea584',
    'C++': '#f34b7d', 'C': '#555555', 'C#': '#178600', 'Shell': '#89e051', 'Ruby': '#701516',
    'PHP': '#4F5D95', 'Kotlin': '#A97BFF', 'Swift': '#F05138', 'Dart': '#00B4AB',
    'Jupyter Notebook': '#DA5B0B', 'Vue': '#41b883', 'Svelte': '#ff3e00', 'Dockerfile': '#384d54',
    'Makefile': '#427819', 'Lua': '#000080', 'R': '#198CE7', 'Scala': '#c22d40', 'Elixir': '#6e4a7e',
    'Haskell': '#5e5086', 'Objective-C': '#438eff', 'PowerShell': '#012456', 'Batchfile': '#C1F12E',
    'MDX': '#fcb32c', 'Astro': '#ff5a03', 'Zig': '#ec915c', 'Perl': '#0298c3', 'Nix': '#7e7eff',
    'Solidity': '#AA6746', 'TeX': '#3D6117', 'Vim Script': '#199f4b', 'Clojure': '#db5855',
}


@register.simple_tag
def icon(name, size=16, cls=''):
    body = ICONS.get(name, '')
    return mark_safe(
        f'<svg class="octicon {cls}" width="{size}" height="{size}" viewBox="0 0 16 16" fill="none" '
        f'stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true">{body}</svg>')


@register.filter
def lang_color(name):
    return LANG_COLORS.get(name, '#8b949e')


@register.simple_tag
def lang_dot(name):
    return format_html('<span class="lang-dot" style="background:{}"></span>', LANG_COLORS.get(name, '#8b949e'))
