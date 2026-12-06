"""README style templates the user can pick from, and optional sections."""

TEMPLATES = {
    'modern': {
        'name': 'Modern Showcase',
        'icon': '✨',
        'tagline': 'Centered hero, badges, emoji headings, feature grid.',
        'guidance': (
            'Open with a centered hero block (HTML <div align="center">) containing the project name, '
            'a one-line tagline and shields.io badges (language, license, stars, last commit). '
            'Use a short emoji in each H2 heading. Present features as a bulleted list with bold lead-ins. '
            'Include a table of contents. Energetic but professional tone.'),
    },
    'minimal': {
        'name': 'Clean Minimal',
        'icon': '◻️',
        'tagline': 'No badges, no emoji. Short, precise, plain Markdown.',
        'guidance': (
            'Plain Markdown only: no HTML, no badges, no emoji. Short sentences. '
            'Keep it as brief as the project allows while still covering what it is, how to install, '
            'and how to use it.'),
    },
    'professional': {
        'name': 'Professional / Enterprise',
        'icon': '🏢',
        'tagline': 'Thorough docs: architecture, config table, API, contributing.',
        'guidance': (
            'Formal, thorough documentation tone. Include an Overview, Architecture section '
            '(with a Mermaid diagram if the structure supports one), a configuration table of environment '
            'variables/settings found in the code, API or module reference where relevant, testing, '
            'deployment, contributing guidelines and license. Use tables where they help.'),
    },
    'fun': {
        'name': 'Fun & Friendly',
        'icon': '🎉',
        'tagline': 'Playful voice, lots of emoji, beginner-friendly steps.',
        'guidance': (
            'Warm, playful voice aimed at beginners. Generous emoji, friendly headings, '
            'numbered step-by-step setup with tips and "heads up" callouts written as GitHub alerts: a line '
            'containing exactly "> [!TIP]" (or "> [!NOTE]"), no bold, followed by "> text" lines. End with a cheerful call to star or contribute. Stay accurate.'),
    },
    'developer': {
        'name': 'Developer Quickstart',
        'icon': '⌨️',
        'tagline': 'Code-first: quickstart commands, examples, project tree.',
        'guidance': (
            'Code-first. Put a Quickstart with copy-pasteable commands right after a one-paragraph intro. '
            'Show usage examples as code blocks, an annotated project structure tree, available '
            'scripts/commands, and troubleshooting. Minimal prose.'),
    },
    'academic': {
        'name': 'Research / Academic',
        'icon': '🎓',
        'tagline': 'Abstract, method, results, reproduction, citation.',
        'guidance': (
            'Structure like a research artifact: Abstract, Motivation, Method/Approach, Repository '
            'layout, Reproducing results (exact commands), Results (only if evidence exists in the repo; '
            'otherwise leave a clearly marked placeholder), Citation (BibTeX placeholder), License.'),
    },
}

DEFAULT_TEMPLATE = 'modern'

SECTIONS = [
    ('badges', 'Badges'),
    ('toc', 'Table of contents'),
    ('features', 'Features'),
    ('tech_stack', 'Tech stack'),
    ('installation', 'Installation'),
    ('usage', 'Usage examples'),
    ('structure', 'Project structure'),
    ('configuration', 'Configuration / env vars'),
    ('screenshots', 'Screenshots placeholder'),
    ('roadmap', 'Roadmap'),
    ('contributing', 'Contributing'),
    ('license', 'License'),
    ('author', 'Author / contact'),
]
DEFAULT_SECTIONS = ['badges', 'toc', 'features', 'tech_stack', 'installation', 'usage',
                    'structure', 'contributing', 'license']
SECTION_LABELS = dict(SECTIONS)
