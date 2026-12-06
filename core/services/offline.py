"""Template-based README writer used when no AI API keys (Groq or NVIDIA) are configured.

It cannot understand code the way the AI model does, but it builds a sensible README from
repo metadata, detected files and the user's answers, in each template's style.
"""
import json
import re

from .templates import TEMPLATES


def _detect(context):
    files = {p.split('/')[-1]: p for p in context.get('tree', []) if not p.endswith('/')}
    key = context.get('key_files', {})
    stack, install, run = [], [], []
    langs = list(context.get('languages', {}).keys())
    stack += langs[:4]

    if 'manage.py' in files:
        stack.append('Django')
        install += ['python -m venv .venv', 'source .venv/bin/activate  # Windows: .venv\\Scripts\\activate']
        if 'requirements.txt' in files:
            install.append('pip install -r requirements.txt')
        run += ['python manage.py migrate', 'python manage.py runserver']
    elif 'requirements.txt' in files or 'pyproject.toml' in files:
        install.append('pip install -r requirements.txt' if 'requirements.txt' in files else 'pip install .')
        for entry in ('main.py', 'app.py', 'cli.py'):
            if entry in files:
                run.append(f'python {files[entry]}')
                break
    if 'package.json' in files:
        install.append('npm install')
        try:
            pkg = json.loads(key.get(files['package.json'], '{}').split('\n... [excerpt')[0])
            scripts = pkg.get('scripts', {})
            deps = {**pkg.get('dependencies', {}), **pkg.get('devDependencies', {})}
            for fw in ('react', 'next', 'vue', 'svelte', 'express', 'vite', '@angular/core', 'tailwindcss'):
                if fw in deps:
                    stack.append(fw.replace('@angular/core', 'Angular').title())
            for s in ('dev', 'start', 'build', 'test'):
                if s in scripts:
                    run.append(f'npm run {s}')
        except ValueError:
            run.append('npm start')
    if 'Cargo.toml' in files:
        install.append('cargo build --release'); run.append('cargo run')
    if 'go.mod' in files:
        install.append('go mod download'); run.append('go run .')
    if 'pom.xml' in files:
        install.append('mvn install'); run.append('mvn spring-boot:run' if 'spring' in key.get(files['pom.xml'], '') else 'mvn exec:java')
    if 'Dockerfile' in files or 'docker-compose.yml' in files:
        stack.append('Docker')
    return list(dict.fromkeys(stack)), install, run


def analyze(context, original_readme, template_key, sections, instructions):
    stack, install, run = _detect(context)
    questions = []
    if not context.get('description'):
        questions.append({'key': 'what_it_does', 'question': 'In one or two sentences, what does this project do?',
                          'reason': 'The repository has no description.', 'placeholder': 'A web app that…'})
    questions.append({'key': 'features', 'question': 'What are the main features? (one per line)',
                      'reason': 'Offline mode cannot read the code to find features.',
                      'placeholder': 'Fetch repos from GitHub\nGenerate READMEs'})
    if 'license' in sections and not context.get('license'):
        questions.append({'key': 'license', 'question': 'Which license should the README mention?',
                          'reason': 'No license file was detected.', 'placeholder': 'MIT'})
    if 'author' in sections:
        questions.append({'key': 'author', 'question': 'Author name and contact (GitHub / email / site)?',
                          'reason': 'For the Author section.', 'placeholder': 'Jane Doe — @janedoe'})
    if context.get('homepage') == '':
        questions.append({'key': 'demo_url', 'question': 'Is there a live demo URL? (leave empty if none)',
                          'reason': 'No homepage is set on the repository.', 'placeholder': 'https://…'})
    return {
        'project_summary': context.get('description') or '',
        'project_type': stack[0] + ' project' if stack else 'Software project',
        'tech_stack': stack,
        'key_features': [],
        'setup_steps': install + run,
        'questions': questions[:5],
    }


def _tree(context, limit=30):
    paths = [p for p in context.get('tree', []) if p.count('/') <= (1 if p.endswith('/') else 0)
             or (p.endswith('/') and p.count('/') == 1)]
    lines = [context['full_name'].split('/')[-1] + '/']
    for p in paths[:limit]:
        depth = p.rstrip('/').count('/')
        lines.append('    ' * depth + '├── ' + p.rstrip('/').split('/')[-1] + ('/' if p.endswith('/') else ''))
    return '\n'.join(lines)


def generate(context, original_readme, template_key, sections, instructions, analysis, answers):
    t = TEMPLATES[template_key]
    style = template_key
    emoji = style in ('modern', 'fun')
    name = context['full_name'].split('/')[-1]
    owner = context['full_name'].split('/')[0]
    full = context['full_name']
    desc = answers.get('what_it_does') or context.get('description') or 'A project by ' + owner + '.'
    features = [f.strip('-• ').strip() for f in (answers.get('features') or '').splitlines() if f.strip()]
    lic = answers.get('license') or context.get('license')
    stack, install, run = _detect(context)

    def h(title, icon):
        return f'## {icon} {title}' if emoji else f'## {title}'

    out = []
    if style == 'modern':
        out.append('<div align="center">\n')
        out.append(f'# {name}\n\n**{desc}**\n')
    else:
        out.append(f"# {name}{' 🎉' if style == 'fun' else ''}\n\n{desc}\n")
    if 'badges' in sections and style != 'minimal':
        lang = (stack[0] if stack else 'code').replace(' ', '%20')
        badges = [f'![Language](https://img.shields.io/badge/language-{lang}-blue)',
                  f'![Stars](https://img.shields.io/github/stars/{full}?style=social)',
                  f'![Last commit](https://img.shields.io/github/last-commit/{full})']
        if lic:
            badges.append(f'![License](https://img.shields.io/badge/license-{lic.replace("-", "--")}-green)')
        out.append(' '.join(badges) + '\n')
    if style == 'modern':
        out.append('</div>\n')
    if answers.get('demo_url'):
        out.append(f"**Live demo:** {answers['demo_url']}\n")

    order = [s for s in ('toc', 'features', 'tech_stack', 'installation', 'usage', 'structure',
                         'configuration', 'screenshots', 'roadmap', 'contributing', 'license', 'author')
             if s in sections]
    titles = {'features': ('Features', '✨'), 'tech_stack': ('Tech Stack', '🛠️'),
              'installation': ('Installation', '📦'), 'usage': ('Usage', '🚀'),
              'structure': ('Project Structure', '📁'), 'configuration': ('Configuration', '⚙️'),
              'screenshots': ('Screenshots', '📸'), 'roadmap': ('Roadmap', '🗺️'),
              'contributing': ('Contributing', '🤝'), 'license': ('License', '📄'), 'author': ('Author', '👤')}
    for s in order:
        if s == 'toc':
            out.append(h('Table of Contents', '📑'))
            out.append('\n'.join(f"- [{titles[x][0]}](#{re.sub(r'[^a-z0-9 -]', '', titles[x][0].lower()).replace(' ', '-')})"
                                 for x in order if x in titles) + '\n')
            continue
        title, icon = titles[s]
        out.append(h(title, icon))
        if s == 'features':
            out.append('\n'.join(f'- {f}' for f in features) if features else '- _Describe the main features here._')
        elif s == 'tech_stack':
            out.append('\n'.join(f'- {x}' for x in stack) or '- _Add the technologies used._')
        elif s == 'installation':
            cmds = [f'git clone {context.get("html_url") or "https://github.com/" + full}.git', f'cd {name}'] + install
            out.append('```bash\n' + '\n'.join(cmds) + '\n```')
        elif s == 'usage':
            out.append('```bash\n' + ('\n'.join(run) or '# add the command that runs the project') + '\n```')
        elif s == 'structure':
            out.append('```text\n' + _tree(context) + '\n```')
        elif s == 'configuration':
            env = context.get('key_files', {}).get('.env.example')
            out.append('Copy `.env.example` to `.env` and fill in:\n\n```env\n' + env + '\n```' if env
                       else '_List environment variables and settings here._')
        elif s == 'screenshots':
            out.append('![Screenshot](docs/screenshot.png)')
        elif s == 'roadmap':
            out.append('- [ ] _Planned feature_')
        elif s == 'contributing':
            out.append('Contributions are welcome! Fork the repo, create a branch, commit your changes and open a pull request.')
        elif s == 'license':
            out.append(f'Distributed under the {lic} license.' if lic else '_Add a license._')
        elif s == 'author':
            out.append(answers.get('author') or f'[@{owner}](https://github.com/{owner})')
        out.append('')
    if style == 'fun':
        out.append('---\n\nIf you like this project, give it a ⭐ — it makes our day! 💛')
    if instructions.strip():
        out.append(f'\n<!-- Requested: {instructions.strip()} (offline mode: add a Groq or NVIDIA API key to apply this) -->')
    md = '\n'.join(out).strip() + '\n'
    return {'readme_markdown': md,
            'change_summary': [f"Built a {t['name']} README from repository metadata (offline mode).",
                               'Add GROQ_API_KEY_1 or NVIDIA_API_KEY to .env for code-aware writing and change requests.']}


# ---- Profile READMEs (no AI) -------------------------------------------------------------
_project_analyze, _project_generate = analyze, generate


def analyze(context, original_readme, template_key, sections, instructions):
    if context.get('kind') not in ('profile', 'org_profile'):
        return _project_analyze(context, original_readme, template_key, sections, instructions)
    p = context.get('profile') or {}
    questions = []
    if not p.get('bio') and not original_readme:
        questions.append({'key': 'headline', 'question': 'In one line, who are you and what do you do?',
                          'reason': 'Your GitHub bio is empty.', 'placeholder': 'IT student building AI tools'})
    questions.append({'key': 'current_focus', 'question': 'What are you working on or learning right now?',
                      'reason': 'For the "Currently" section.', 'placeholder': 'Multi-agent LLM apps'})
    return {'project_summary': p.get('bio', ''), 'project_type': 'GitHub profile README',
            'tech_stack': list(context.get('language_usage', {})), 'key_features': [], 'setup_steps': [],
            'questions': questions}


def generate(context, original_readme, template_key, sections, instructions, analysis, answers):
    if context.get('kind') not in ('profile', 'org_profile'):
        return _project_generate(context, original_readme, template_key, sections, instructions, analysis, answers)
    p = context.get('profile') or {}
    login = p.get('login') or context['full_name'].split('/')[0]
    out = [f"# Hi 👋, I'm {p.get('name') or login}", '']
    headline = answers.get('headline') or p.get('bio')
    if headline:
        out += [headline, '']
    if answers.get('current_focus'):
        out += [f"- 🔭 Currently working on: {answers['current_focus']}", '']
    if 'featured_projects' in sections and context.get('top_repos'):
        out += ['## Featured projects', '']
        out += [f"- [{r['name']}]({r['url']})" + (f" – {r['description']}" if r.get('description') else '')
                for r in context['top_repos'][:5]] + ['']
    if 'github_stats' in sections:
        out += ['## GitHub stats', '',
                f'![GitHub stats](https://github-profile-summary-cards.vercel.app/api/cards/stats?username={login}&theme=github)', '']
    if original_readme:
        out += ['<!-- Your previous profile README is kept below. Add Groq or NVIDIA keys for a full rewrite. -->',
                '', original_readme.strip(), '']
    return {'readme_markdown': '\n'.join(out),
            'change_summary': ['Built a simple profile README from your GitHub profile (offline mode).',
                               'Add GROQ_API_KEY_1 or NVIDIA_API_KEY to .env for a full AI rewrite.']}
