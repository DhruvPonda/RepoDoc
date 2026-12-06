import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import ratelimit
from .forms import LoginForm, SignupForm
from .models import ReadmeDraft, ReadmeVersion, Repository
from .services import ai, github, offline
from .services.render import collapse_equal, fix_branch_links, render_markdown, side_by_side_diff, unified_rows
from .services.templates import PROFILE_KINDS, TEMPLATES, options_for

CACHE_FOR = timedelta(hours=1)
log = logging.getLogger('core')


# ---- helpers -------------------------------------------------------------------

def _engine():
    """Groq when configured, otherwise the offline template writer."""
    return (ai, False) if ai.ai_configured() else (offline, True)


def _public_error(request, exc):
    """Visitors get a plain explanation; staff (and local development) see the technical detail."""
    detail = str(exc)
    log.warning('%s for user %s: %s', type(exc).__name__, getattr(request.user, 'pk', None), detail)
    if settings.DEBUG or request.user.is_staff:
        return detail
    low = detail.lower()
    if isinstance(exc, github.GitHubError):
        if 'rate limit' in low:
            return 'GitHub is limiting requests right now. Please try again in a few minutes.'
        if 'not found' in low:
            return "We couldn't find that on GitHub. Check the spelling; private repositories aren't supported."
        if 'reach' in low:
            return "We couldn't reach GitHub. Please try again in a moment."
        return detail.split(' Add a GITHUB_TOKEN')[0]
    if 'rate limit' in low or 'busy' in low:
        return 'Our AI writers are busy right now. Please try again in a minute.'
    if 'cut off' in low:
        return 'The README came out too long. Choose fewer sections and try again.'
    if 'too large' in low:
        return 'This repository is too large to analyze right now. Please try again later.'
    if 'change requests need ai' in low:
        return 'Change requests are not available right now.'
    return 'Something went wrong while writing your README. Please try again.'


def _quota_exceeded(request, cost=1):
    allowed, wait = ratelimit.ai_action_allowed(request, cost)
    if not allowed:
        minutes = max(1, round(wait / 60))
        messages.error(request, f"You've used your {settings.AI_ACTIONS_PER_HOUR} AI actions for this hour. "
                                f'You can continue in about {minutes} minute{"s" if minutes != 1 else ""}.')
    return not allowed


def _get_repo(owner, name, refresh=False):
    repo = Repository.objects.filter(full_name__iexact=f'{owner}/{name}').first()
    # 'kind' was added later: refetch older snapshots so profile repos get their person data.
    if repo and not refresh and 'kind' in repo.context and timezone.now() - repo.fetched_at < CACHE_FOR:
        return repo
    try:
        meta, readme, readme_path, context = github.fetch_repo(owner, name)
    except github.GitHubError:
        if repo is None or refresh:
            raise
        # GitHub is unreachable or rate limited: keep working from the copy we already have.
        if 'kind' not in repo.context:
            repo.context['kind'] = 'profile' if repo.name.lower() == repo.owner.lower() else 'project'
        return repo
    repo, _ = Repository.objects.update_or_create(
        full_name=meta['full_name'],
        defaults=dict(
            owner=meta['owner']['login'], name=meta['name'], description=meta.get('description') or '',
            html_url=meta.get('html_url', ''), default_branch=meta.get('default_branch') or 'main',
            stars=meta.get('stargazers_count', 0), forks=meta.get('forks_count', 0),
            language=meta.get('language') or '', original_readme=readme, readme_path=readme_path,
            context=context,
        ),
    )
    return repo


def _as_dict(result):
    """AI results come back as (pydantic_object, model_name); offline ones as a plain dict."""
    model = 'offline'
    if isinstance(result, tuple):
        result, model = result
    data = result.model_dump() if hasattr(result, 'model_dump') else dict(result)
    data['_model'] = model
    return data


def _write_version(draft, template, change_request='', base_content=None):
    """Generate (or refine) a README and save it as the draft's next version."""
    engine, is_offline = _engine()
    repo = draft.repo
    if change_request:
        if is_offline:
            raise ai.AIError('Change requests need AI. Add GROQ_API_KEY_1 or NVIDIA_API_KEY to your .env file and restart.')
        result = ai.refine(repo.context, base_content, template, change_request)
    else:
        result = engine.generate(repo.context, repo.original_readme, template, draft.sections,
                                 draft.instructions, draft.analysis, draft.answers)
    result = _as_dict(result)
    number = (draft.versions.order_by('-number').values_list('number', flat=True).first() or 0) + 1
    return ReadmeVersion.objects.create(
        draft=draft, number=number, template=template,
        content=fix_branch_links(result['readme_markdown'].strip(), repo.full_name, repo.default_branch) + '\n',
        change_request=change_request, change_summary=result['change_summary'], model=result['_model'],
    )


# ---- pages -------------------------------------------------------------------------

def home(request):
    if request.method == 'POST':
        try:
            owner, name = github.parse_input(request.POST.get('q'))
        except github.GitHubError as exc:
            messages.error(request, _public_error(request, exc))
            return redirect('home')
        if name:
            return redirect('repo_detail', owner=owner, name=name)
        return redirect('user_repos', username=owner)
    mine = request.user.is_authenticated
    return render(request, 'core/home.html', {
        'recent_repos': Repository.objects.filter(drafts__owner=request.user).distinct()[:6] if mine else [],
        'recent_drafts': ReadmeDraft.objects.filter(owner=request.user).select_related('repo')[:6] if mine else [],
        'templates': options_for('project')[0],
        'profile_templates': options_for('profile')[0],
        'faq': FAQ,
    })


# Shown on the landing page and published as FAQPage structured data.
FAQ = [
    ('What is RepoDoc?',
     'RepoDoc is an AI README generator for GitHub. You point it at a repository, it reads the code and existing '
     'README, asks you about anything it cannot find, and writes a complete README.md in the template you choose.'),
    ('Is RepoDoc free?',
     'Yes. Create a free account and generate READMEs for any public GitHub repository. Each account gets a number '
     'of AI actions per hour to keep the service fast for everyone.'),
    ('Does it work with private repositories?',
     'Not yet. RepoDoc reads public repositories through the GitHub API, and it never asks for your GitHub password '
     'or write access to your code.'),
    ('Can it write my GitHub profile README?',
     'Yes. Open the repository named after your username (for example <code>octocat/octocat</code>). RepoDoc detects '
     'it as a profile README and writes about you: your skills, featured projects, GitHub stats and contact links.'),
    ('Will it make things up?',
     'RepoDoc only uses facts from your repository, your GitHub profile and your answers. When something is missing it '
     'asks, and if you skip a question it leaves a placeholder instead of guessing. Skill icons and stats widgets are '
     'checked automatically.'),
    ('How do I get the README into my repository?',
     'Copy the Markdown or download README.md, then commit it to the root of your repository. GitHub shows it on the '
     'repository page (or on your profile, for a profile README).'),
    ('Can I change the README after it is written?',
     'Yes. Describe the change in plain English, such as "add a Docker section", or switch to another template. Every '
     'change is a new version you can compare against the original as rendered output, Markdown or a diff.'),
]


@login_required
def user_repos(request, username):
    try:
        user, repos = github.list_repos(username)
    except github.GitHubError as exc:
        messages.error(request, _public_error(request, exc))
        return redirect('home')
    languages = sorted({r['language'] for r in repos if r.get('language')})
    return render(request, 'core/user_repos.html', {'gh_user': user, 'repos': repos, 'languages': languages})


@login_required
def repo_detail(request, owner, name):
    try:
        repo = _get_repo(owner, name, refresh=request.GET.get('refresh') == '1')
    except github.GitHubError as exc:
        messages.error(request, _public_error(request, exc))
        return redirect('home')
    if request.GET.get('refresh') == '1':
        messages.success(request, 'Fetched the latest version from GitHub.')
        return redirect('repo_detail', owner=repo.owner, name=repo.name)
    ctx = repo.context
    templates, default_template, sections, default_sections = options_for(ctx.get('kind'))
    langs = ctx.get('languages', {})
    total = sum(langs.values()) or 1
    return render(request, 'core/repo_detail.html', {
        'repo': repo,
        'readme_html': render_markdown(repo.original_readme, repo.full_name, repo.default_branch),
        'languages': [(k, round(v * 100 / total, 1)) for k, v in langs.items()],
        'templates': templates, 'default_template': default_template,
        'sections': sections, 'default_sections': default_sections,
        'is_profile': repo.context.get('kind') in PROFILE_KINDS, 'kind': repo.context.get('kind'),
        'drafts': repo.drafts.filter(owner=request.user),
        'offline': not ai.ai_configured(),
    })


@login_required
@require_POST
def start_draft(request, owner, name):
    repo = get_object_or_404(Repository, owner=owner, name=name)
    templates, default_template, all_sections, _ = options_for(repo.context.get('kind'))
    template = request.POST.get('template', default_template)
    if template not in templates:
        template = default_template
    sections = [s for s in request.POST.getlist('sections') if s in dict(all_sections)]
    instructions = request.POST.get('instructions', '')[:4000]
    engine, is_offline = _engine()
    if not is_offline and _quota_exceeded(request, cost=2):
        return redirect('repo_detail', owner=owner, name=name)
    try:
        analysis = _as_dict(engine.analyze(repo.context, repo.original_readme, template, sections, instructions))
    except ai.AIError as exc:
        messages.error(request, _public_error(request, exc))
        return redirect('repo_detail', owner=owner, name=name)

    questions = analysis.pop('questions', [])
    analysis.pop('_model', None)
    draft = ReadmeDraft.objects.create(
        owner=request.user, repo=repo, template=template, sections=sections, instructions=instructions, analysis=analysis,
        questions=questions, offline=is_offline,
        status=ReadmeDraft.STATUS_QUESTIONS if questions else ReadmeDraft.STATUS_READY,
    )
    if questions:
        return redirect('draft_questions', pk=draft.pk)
    try:
        _write_version(draft, template)
    except ai.AIError as exc:
        messages.error(request, _public_error(request, exc))
        return redirect('repo_detail', owner=owner, name=name)
    return redirect('draft_detail', pk=draft.pk)


@login_required
def draft_questions(request, pk):
    draft = get_object_or_404(ReadmeDraft.objects.select_related('repo'), pk=pk, owner=request.user)
    if request.method == 'POST':
        if draft.status == ReadmeDraft.STATUS_READY and draft.versions.exists():
            return redirect('draft_detail', pk=pk)  # already written (e.g. the form was submitted twice)
        if not draft.offline and _quota_exceeded(request):
            return redirect('draft_questions', pk=pk)
        skip = 'skip' in request.POST
        draft.answers = {q['key']: ('' if skip else request.POST.get(f"q_{q['key']}", '').strip()[:2000])
                         for q in draft.questions}
        draft.status = ReadmeDraft.STATUS_READY
        draft.save()
        try:
            _write_version(draft, draft.template)
        except ai.AIError as exc:
            messages.error(request, _public_error(request, exc))
            return redirect('draft_questions', pk=pk)
        return redirect('draft_detail', pk=pk)
    return render(request, 'core/questions.html', {
        'draft': draft, 'repo': draft.repo, 'template': TEMPLATES[draft.template],
        'items': [(q, draft.answers.get(q['key'], '')) for q in draft.questions],
    })


@login_required
def draft_detail(request, pk):
    draft = get_object_or_404(ReadmeDraft.objects.select_related('repo'), pk=pk, owner=request.user)
    if draft.status == ReadmeDraft.STATUS_QUESTIONS or not draft.versions.exists():
        return redirect('draft_questions', pk=pk)
    repo = draft.repo
    versions = list(draft.versions.all())
    by_number = {v.number: v for v in versions}
    try:
        current = by_number.get(int(request.GET.get('v', versions[-1].number)), versions[-1])
    except ValueError:
        current = versions[-1]

    # What to compare against: the original README, or another version.
    base_param = request.GET.get('base') or (str(current.number - 1) if current.number > 1 else 'original')
    if base_param != 'original' and base_param.isdigit() and int(base_param) in by_number \
            and int(base_param) != current.number:
        base_content, base_label = by_number[int(base_param)].content, f'Version {base_param}'
    else:
        base_param, base_content = 'original', repo.original_readme
        base_label = 'Original README' if repo.original_readme else 'Original (no README)'

    rows, stats = side_by_side_diff(base_content, current.content)
    split_rows = collapse_equal(rows)
    return render(request, 'core/draft_detail.html', {
        'draft': draft, 'repo': repo, 'versions': versions, 'current': current,
        'base_param': base_param, 'base_label': base_label, 'base_content': base_content,
        'base_html': render_markdown(base_content, repo.full_name, repo.default_branch),
        'new_html': render_markdown(current.content, repo.full_name, repo.default_branch),
        'diff_rows': split_rows, 'unified_rows': unified_rows(split_rows), 'stats': stats,
        'templates': options_for(repo.context.get('kind'))[0], 'template': TEMPLATES[current.template],
        'is_profile': repo.context.get('kind') in PROFILE_KINDS,
        'answered': [(q, draft.answers.get(q['key'], '')) for q in draft.questions],
        'offline': not ai.ai_configured(),
        'suggestions': ['Make it shorter and punchier', 'Add a Docker setup section',
                        'Add a FAQ section', 'Translate it to Hindi', 'Add more usage examples',
                        'Add a Mermaid architecture diagram'],
    })


@login_required
@require_POST
def refine_draft(request, pk):
    draft = get_object_or_404(ReadmeDraft, pk=pk, owner=request.user)
    base = draft.versions.filter(number=request.POST.get('version')).first() or draft.latest
    change = request.POST.get('change_request', '').strip()[:4000]
    if not change:
        messages.error(request, 'Describe the change you want.')
        return redirect(f'/draft/{pk}/?v={base.number}')
    if _quota_exceeded(request):
        return redirect(f'/draft/{pk}/?v={base.number}')
    try:
        v = _write_version(draft, base.template, change_request=change, base_content=base.content)
    except ai.AIError as exc:
        messages.error(request, _public_error(request, exc))
        return redirect(f'/draft/{pk}/?v={base.number}')
    messages.success(request, f'Version {v.number} created from your change request.')
    return redirect(f'/draft/{pk}/?v={v.number}&base={base.number}&tab=changes')


@login_required
@require_POST
def retemplate_draft(request, pk):
    draft = get_object_or_404(ReadmeDraft, pk=pk, owner=request.user)
    template = request.POST.get('template')
    if template not in options_for(draft.repo.context.get('kind'))[0]:
        messages.error(request, 'Unknown template.')
        return redirect('draft_detail', pk=pk)
    prev = draft.latest
    if not draft.offline and _quota_exceeded(request):
        return redirect('draft_detail', pk=pk)
    try:
        v = _write_version(draft, template)
    except ai.AIError as exc:
        messages.error(request, _public_error(request, exc))
        return redirect('draft_detail', pk=pk)
    messages.success(request, f"Version {v.number} rewritten in the {TEMPLATES[template]['name']} template.")
    return redirect(f'/draft/{pk}/?v={v.number}&base={prev.number}&tab=output')


@login_required
def download_version(request, pk, number):
    v = get_object_or_404(ReadmeVersion, draft_id=pk, number=number, draft__owner=request.user)
    resp = HttpResponse(v.content, content_type='text/markdown; charset=utf-8')
    resp['Content-Disposition'] = 'attachment; filename="README.md"'
    return resp


@login_required
@require_POST
def delete_draft(request, pk):
    draft = get_object_or_404(ReadmeDraft.objects.select_related('repo'), pk=pk, owner=request.user)
    repo = draft.repo
    draft.delete()
    messages.success(request, 'Draft deleted.')
    return redirect('repo_detail', owner=repo.owner, name=repo.name)


# ---- accounts ----------------------------------------------------------------------

def signup(request):
    if request.user.is_authenticated:
        return redirect('home')
    form = SignupForm(request.POST or None)
    if request.method == 'POST':
        allowed, wait = ratelimit.hit('signup', ratelimit.client_ip(request), settings.SIGNUPS_PER_HOUR, 3600)
        if not allowed:
            return render(request, 'registration/signup.html', {'form': form, 'throttled': True}, status=429)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        # Drafts made before accounts existed belong to nobody: give them to the first account.
        claimed = 0
        if user._meta.model.objects.count() == 1:
            claimed = ReadmeDraft.objects.filter(owner__isnull=True).update(owner=user)
        login(request, user, backend='core.auth_backends.UsernameOrEmailBackend')
        messages.success(request, f'Welcome to RepoDoc, {user.username}!'
                                  + (f' {claimed} earlier draft{"s" if claimed != 1 else ""} moved into your account.'
                                     if claimed else ''))
        nxt = request.POST.get('next') or request.GET.get('next')
        if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()},
                                                   require_https=request.is_secure()):
            return redirect(nxt)
        return redirect('home')
    return render(request, 'registration/signup.html', {'form': form})


@login_required
def account(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    for f in form.fields.values():
        f.help_text = ''
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)  # stay logged in after the change
        messages.success(request, 'Your password was changed.')
        return redirect('account')
    drafts = ReadmeDraft.objects.filter(owner=request.user)
    return render(request, 'registration/account.html', {
        'form': form,
        'draft_count': drafts.count(),
        'version_count': ReadmeVersion.objects.filter(draft__owner=request.user).count(),
        'repo_count': drafts.values('repo').distinct().count(),
    })


@login_required
def delete_account(request):
    """Permanently delete the signed-in user's account, drafts and versions (password required)."""
    error = ''
    if request.method == 'POST':
        if not request.user.check_password(request.POST.get('password', '')):
            error = 'That password is not correct.'
        elif request.POST.get('confirm', '').strip().lower() != request.user.username.lower():
            error = 'Type your username exactly to confirm.'
        else:
            user = request.user
            log.info('Account %s deleted by its owner', user.pk)
            logout(request)
            user.delete()  # drafts and versions are deleted with it (on_delete=CASCADE)
            messages.success(request, 'Your account and all your drafts were permanently deleted.')
            return redirect('home')
    drafts = ReadmeDraft.objects.filter(owner=request.user)
    return render(request, 'registration/delete_account.html', {
        'error': error, 'draft_count': drafts.count(),
        'version_count': ReadmeVersion.objects.filter(draft__owner=request.user).count(),
    }, status=400 if error else 200)


def legal_page(request, page):
    return render(request, f'legal/{page}.html', {
        'operator': settings.SITE_OPERATOR, 'contact_email': settings.CONTACT_EMAIL,
        'jurisdiction': settings.LEGAL_JURISDICTION, 'updated': settings.LEGAL_UPDATED,
        'ai_actions_per_hour': settings.AI_ACTIONS_PER_HOUR,
    })


class LoginView(auth_views.LoginView):
    """Django's login with a cap on attempts per IP address (slows down password guessing)."""
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        allowed, wait = ratelimit.hit('login', ratelimit.client_ip(request), settings.LOGIN_ATTEMPTS_PER_15_MIN, 900)
        if not allowed:
            form = self.get_form()
            form.errors.clear()
            return self.render_to_response(self.get_context_data(form=form, throttled=max(1, round(wait / 60))),
                                           status=429)
        return super().post(request, *args, **kwargs)


# ---- SEO -------------------------------------------------------------------------------

def robots_txt(request):
    base = settings.SITE_URL or request.build_absolute_uri('/').rstrip('/')
    lines = ['User-agent: *', 'Allow: /$', 'Allow: /signup/', 'Allow: /static/',
             'Disallow: /r/', 'Disallow: /u/', 'Disallow: /draft/', 'Disallow: /account/', 'Disallow: /admin/',
             'Disallow: /password-reset/', '', f'Sitemap: {base}/sitemap.xml', '']
    return HttpResponse('\n'.join(lines), content_type='text/plain')
