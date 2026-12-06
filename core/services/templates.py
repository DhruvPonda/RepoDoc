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


# ---- Profile READMEs (github.com/<user>) ---------------------------------------------
for _t in TEMPLATES.values():
    _t['kind'] = 'project'

PROFILE_TEMPLATES = {
    'profile_classic': {
        'name': 'Classic Intro',
        'icon': '👋',
        'tagline': '"Hi, I\'m …" header, about-me bullets, skill icons, stats, socials.',
        'guidance': (
            'The classic profile layout: a "Hi 👋, I\'m <name>" heading with a one-line headline, a short '
            'bulleted About me with one emoji per bullet (what I do, currently working on, learning, '
            'looking for, how to reach me), a skill-icons row, the GitHub stats cards, and social badges. '
            'Friendly first-person voice. Fits on about one screen.'),
    },
    'profile_dashboard': {
        'name': 'Developer Dashboard',
        'icon': '📊',
        'tagline': 'Typing header, skill grid, stats + streak + top languages, project table.',
        'guidance': (
            'A centered, visual dashboard: a typing-SVG header with 3–4 short lines about me, a brief intro, '
            'skill icons grouped by category (Languages, Frameworks & libraries, Data/ML, Tools), a stats '
            'section with the stats card and top-languages card side by side plus the streak card, a '
            'Featured projects table (project, what it does, stack), and social badges. Use <div align="center"> '
            'blocks and <picture> tags so cards follow the viewer\'s light/dark theme.'),
    },
    'profile_resume': {
        'name': 'Professional / Resume',
        'icon': '💼',
        'tagline': 'Recruiter-focused: headline, focus, skills table, projects, contact.',
        'guidance': (
            'Recruiter-focused and restrained: name and headline, a 2–3 sentence summary, "Currently" (role, '
            'study, what I am open to), Experience & research highlights only from the given facts, a skills '
            'table grouped by category, Featured projects with one line of impact each and their stack, and '
            'contact links. Few emoji, no animations, no visitor counter.'),
    },
    'profile_minimal': {
        'name': 'Minimal',
        'icon': '✏️',
        'tagline': 'A few honest lines and links. No widgets, no badges.',
        'guidance': (
            'Plain Markdown, under ~20 lines: one heading with my name, two or three sentences about what I do '
            'and what I am working on, a short list of featured projects as links, and a single line of contact '
            'links. No images, widgets, badges or emoji headings.'),
    },
    'profile_creative': {
        'name': 'Creative & Fun',
        'icon': '🎨',
        'tagline': 'Playful voice, typing header, fun facts, collapsible sections.',
        'guidance': (
            'Playful and personal: a typing-SVG header, a warm intro, "Things I\'m into" with emoji, '
            'collapsible <details> sections for fun facts or learning journey, skill icons, a stats card, and '
            'a friendly sign-off with socials. Personality without inventing facts.'),
    },
}
for _t in PROFILE_TEMPLATES.values():
    _t['kind'] = 'profile'
TEMPLATES.update(PROFILE_TEMPLATES)
DEFAULT_PROFILE_TEMPLATE = 'profile_classic'

PROFILE_SECTIONS = [
    ('about', 'About me'),
    ('current_focus', 'Currently working on / learning'),
    ('skills', 'Skills & tech stack'),
    ('featured_projects', 'Featured projects'),
    ('experience', 'Experience & research'),
    ('github_stats', 'GitHub stats cards'),
    ('socials', 'Socials & contact'),
    ('open_to', 'Open to (internships, collaboration…)'),
    ('fun_fact', 'Fun facts'),
    ('visitor_counter', 'Profile visitor counter'),
]
DEFAULT_PROFILE_SECTIONS = ['about', 'current_focus', 'skills', 'featured_projects', 'github_stats', 'socials']
SECTION_LABELS.update(dict(PROFILE_SECTIONS))

PROFILE_KINDS = ('profile', 'org_profile')


def options_for(kind):
    """(templates, default_template, sections, default_sections) for a repo kind."""
    if kind in PROFILE_KINDS:
        return PROFILE_TEMPLATES, DEFAULT_PROFILE_TEMPLATE, PROFILE_SECTIONS, DEFAULT_PROFILE_SECTIONS
    project = {k: v for k, v in TEMPLATES.items() if v['kind'] == 'project'}
    return project, DEFAULT_TEMPLATE, SECTIONS, DEFAULT_SECTIONS
