from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import ReadmeDraft, ReadmeVersion, Repository

User = get_user_model()


def make_draft(owner, name='demo'):
    repo, _ = Repository.objects.get_or_create(
        full_name=f'octo/{name}', defaults=dict(owner='octo', name=name, context={'full_name': f'octo/{name}'}))
    draft = ReadmeDraft.objects.create(owner=owner, repo=repo, template='minimal', sections=[])
    ReadmeVersion.objects.create(draft=draft, number=1, content='# Demo\n', template='minimal')
    return draft


class SignupLoginTests(TestCase):
    def signup(self, username='alice', email='alice@example.com', password='Str0ng-pass-123', **extra):
        return self.client.post(reverse('signup'), {'username': username, 'email': email,
                                                    'password1': password, 'password2': password, **extra})

    def test_signup_logs_in_and_first_user_claims_old_drafts(self):
        orphan = make_draft(owner=None)
        resp = self.signup()
        self.assertRedirects(resp, reverse('home'))
        user = User.objects.get(username='alice')
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        orphan.refresh_from_db()
        self.assertEqual(orphan.owner, user)

    def test_second_user_does_not_claim_drafts(self):
        self.signup()
        self.client.post(reverse('logout'))
        orphan = make_draft(owner=None, name='later')
        self.signup(username='bob', email='bob@example.com')
        orphan.refresh_from_db()
        self.assertIsNone(orphan.owner)

    def test_duplicate_email_and_username_rejected(self):
        self.signup()
        self.client.post(reverse('logout'))
        resp = self.signup(username='ALICE', email='other@example.com')
        self.assertContains(resp, 'already taken')
        resp = self.signup(username='alice2', email='Alice@Example.com')
        self.assertContains(resp, 'already exists')
        self.assertEqual(User.objects.count(), 1)

    def test_weak_password_rejected(self):
        resp = self.signup(password='12345678')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_login_with_username_or_email(self):
        User.objects.create_user('carol', 'carol@example.com', 'Str0ng-pass-123')
        for ident in ('carol', 'CAROL', 'carol@example.com', 'Carol@Example.com'):
            self.client.post(reverse('logout'))
            resp = self.client.post(reverse('login'), {'username': ident, 'password': 'Str0ng-pass-123'})
            self.assertRedirects(resp, reverse('home'), msg_prefix=ident)

    def test_wrong_password_shows_error(self):
        User.objects.create_user('carol', 'carol@example.com', 'Str0ng-pass-123')
        resp = self.client.post(reverse('login'), {'username': 'carol', 'password': 'nope'})
        self.assertContains(resp, 'Incorrect username/email or password')

    def test_signup_next_cannot_redirect_off_site(self):
        resp = self.signup(next='https://evil.example.com/')
        self.assertRedirects(resp, reverse('home'))

    def test_password_change_keeps_session(self):
        User.objects.create_user('dan', 'dan@example.com', 'Str0ng-pass-123')
        self.client.login(username='dan', password='Str0ng-pass-123')
        resp = self.client.post(reverse('account'), {'old_password': 'Str0ng-pass-123',
                                                     'new_password1': 'N3w-pass-456!', 'new_password2': 'N3w-pass-456!'})
        self.assertRedirects(resp, reverse('account'))
        self.assertEqual(self.client.get(reverse('account')).status_code, 200)  # still signed in


class AccessTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user('alice', 'alice@example.com', 'Str0ng-pass-123')
        self.bob = User.objects.create_user('bob', 'bob@example.com', 'Str0ng-pass-123')
        self.draft = make_draft(self.alice)

    def test_anonymous_is_sent_to_login(self):
        for url in (reverse('draft_detail', args=[self.draft.pk]), reverse('repo_detail', args=['octo', 'demo']),
                    reverse('user_repos', args=['octo']), reverse('account')):
            resp = self.client.get(url)
            self.assertRedirects(resp, f"{reverse('login')}?next={url}", fetch_redirect_response=False)

    def test_home_is_public(self):
        self.assertContains(self.client.get(reverse('home')), 'Get started free')

    def test_other_users_cannot_see_or_change_a_draft(self):
        self.client.force_login(self.bob)
        pk = self.draft.pk
        self.assertEqual(self.client.get(reverse('draft_detail', args=[pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('draft_questions', args=[pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('download_version', args=[pk, 1])).status_code, 404)
        self.assertEqual(self.client.post(reverse('refine_draft', args=[pk]), {'change_request': 'x'}).status_code, 404)
        self.assertEqual(self.client.post(reverse('delete_draft', args=[pk])).status_code, 404)
        self.assertTrue(ReadmeDraft.objects.filter(pk=pk).exists())

    def test_owner_sees_draft_and_home_lists_only_own_drafts(self):
        make_draft(self.bob, name='bobs')
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse('draft_detail', args=[self.draft.pk])).status_code, 200)
        home = self.client.get(reverse('home'))
        self.assertContains(home, 'octo/demo')
        self.assertNotContains(home, 'octo/bobs')

    def test_logout_requires_post(self):
        self.client.force_login(self.alice)
        self.client.post(reverse('logout'))
        resp = self.client.get(reverse('draft_detail', args=[self.draft.pk]))
        self.assertEqual(resp.status_code, 302)


class ProfileReadmeTests(TestCase):
    """Profile READMEs (user/user repos): detection and the deterministic output fixes."""
    evidence = 'I use Python, Django, Pandas and Streamlit. MySQL too.'

    def clean(self, md, sections=None):
        from .services.ai import clean_profile_readme
        return clean_profile_readme(md, 'RealUser', self.evidence, sections)

    def test_repo_kind(self):
        from .services.github import repo_kind
        user = {'login': 'Dev', 'type': 'User'}
        self.assertEqual(repo_kind({'owner': user, 'name': 'dev'}), 'profile')
        self.assertEqual(repo_kind({'owner': user, 'name': 'tool'}), 'project')
        self.assertEqual(repo_kind({'owner': {'login': 'Org', 'type': 'Organization'}, 'name': '.github'}), 'org_profile')

    def test_skill_icons_are_valid_and_backed_by_evidence(self):
        out = self.clean('![s](https://skillicons.dev/icons?i=python,sklearn,docker,django,notreal&perline=8)')
        self.assertIn('icons?i=py,django&perline=8', out)  # docker: no evidence; sklearn: no evidence here

    def test_icons_without_a_valid_id_become_badges_or_go(self):
        out = self.clean('![Pandas](https://skillicons.dev/icons?i=pandas)\n![Rust](https://skillicons.dev/icons?i=rust)\n'
                         '![Streamlit](https://skillicons.dev/icons?i=github)')
        self.assertIn('img.shields.io/badge/Pandas', out)
        self.assertIn('img.shields.io/badge/Streamlit', out)
        self.assertNotIn('Rust', out)

    def test_widgets_use_the_real_username(self):
        out = self.clean('![s](https://streak-stats.demolab.com?user=other)'
                         '![c](https://github-profile-summary-cards.vercel.app/api/cards/stats?username=typo&theme=github)')
        self.assertIn('user=RealUser', out)
        self.assertIn('cards/stats?username=RealUser&theme=github', out)

    def test_broken_stats_service_is_replaced(self):
        out = self.clean('<img src="https://github-readme-stats.vercel.app/api?username=typo&show_icons=true">'
                         '![l](https://github-readme-stats.vercel.app/api/top-langs/?username=x&theme=github_dark)')
        self.assertNotIn('github-readme-stats.vercel.app', out)
        self.assertIn('cards/stats?username=RealUser&theme=github"', out)
        self.assertIn('cards/repos-per-language?username=RealUser&theme=github_dark', out)

    def test_visitor_counter_removed_unless_requested(self):
        md = '![v](https://komarev.com/ghpvc/?username=RealUser)'
        self.assertNotIn('komarev', self.clean(md, sections=['about']))
        self.assertIn('komarev', self.clean(md, sections=['visitor_counter']))

    def test_profile_repos_get_profile_templates(self):
        from .services.templates import options_for
        self.assertIn('profile_classic', options_for('profile')[0])
        self.assertNotIn('profile_classic', options_for('project')[0])


@override_settings(AI_ACTIONS_PER_HOUR=2, LOGIN_ATTEMPTS_PER_15_MIN=3)
class LaunchReadinessTests(TestCase):
    """SEO plumbing, quotas, throttles and the public-facing error behaviour."""

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('erin', 'erin@example.com', 'Str0ng-pass-123')

    def test_robots_and_sitemap(self):
        robots = self.client.get('/robots.txt').content.decode()
        self.assertIn('Disallow: /draft/', robots)
        self.assertIn('Sitemap:', robots)
        sitemap = self.client.get('/sitemap.xml').content.decode()
        self.assertIn('<loc>', sitemap)
        self.assertNotIn('/draft/', sitemap)

    def test_landing_is_indexable_and_private_pages_are_not(self):
        home = self.client.get(reverse('home')).content.decode()
        self.assertIn('content="index, follow"', home)
        self.assertIn('application/ld+json', home)
        self.assertIn('og:image', home)
        self.client.force_login(self.user)
        draft = make_draft(self.user)
        page = self.client.get(reverse('draft_detail', args=[draft.pk])).content.decode()
        self.assertIn('content="noindex, nofollow"', page)

    def test_ai_quota_blocks_extra_actions(self):
        from . import ratelimit
        self.client.force_login(self.user)
        request = self.client.get(reverse('home')).wsgi_request
        self.assertEqual([ratelimit.ai_action_allowed(request)[0] for _ in range(3)], [True, True, False])
        self.assertEqual(ratelimit.ai_actions_left(self.user), 0)

    def test_change_request_respects_quota(self):
        self.client.force_login(self.user)
        draft = make_draft(self.user)
        cache.set(f'rl:ai:{self.user.pk}:{int(__import__("time").time()) // 3600 * 3600}', 99, 3600)
        resp = self.client.post(reverse('refine_draft', args=[draft.pk]), {'change_request': 'shorter'}, follow=True)
        self.assertContains(resp, 'AI actions for this hour')
        self.assertEqual(draft.versions.count(), 1)

    def test_answering_questions_twice_does_not_write_twice(self):
        self.client.force_login(self.user)
        draft = make_draft(self.user)  # already has a version and is ready
        resp = self.client.post(reverse('draft_questions', args=[draft.pk]), {})
        self.assertRedirects(resp, reverse('draft_detail', args=[draft.pk]))
        self.assertEqual(draft.versions.count(), 1)

    def test_login_attempts_are_limited(self):
        for _ in range(3):
            self.client.post(reverse('login'), {'username': 'erin', 'password': 'wrong'})
        resp = self.client.post(reverse('login'), {'username': 'erin', 'password': 'Str0ng-pass-123'})
        self.assertEqual(resp.status_code, 429)
        self.assertContains(resp, 'Too many sign-in attempts', status_code=429)

    def test_password_reset_sends_email(self):
        from django.core import mail
        resp = self.client.post(reverse('password_reset'), {'email': 'ERIN@example.com'})
        self.assertRedirects(resp, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/password-reset/', mail.outbox[0].body)

    @override_settings(DEBUG=False)
    def test_visitors_get_friendly_errors_without_server_details(self):
        from .services import github
        from .views import _public_error
        request = self.client.get(reverse('home')).wsgi_request
        request.user = self.user
        msg = _public_error(request, github.GitHubError('GitHub rate limit reached. Add a GITHUB_TOKEN to your .env file.'))
        self.assertNotIn('.env', msg)
        self.assertIn('try again', msg)

    def test_unknown_page_uses_custom_404(self):
        with self.settings(DEBUG=False):
            resp = self.client.get('/no-such-page/')
        self.assertContains(resp, "couldn't find that page", status_code=404)


class LegalAndAccountDeletionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('fay', 'fay@example.com', 'Str0ng-pass-123')

    def test_legal_pages_are_public_indexable_and_linked(self):
        for name in ('privacy', 'terms'):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'content="index, follow"')
            self.assertContains(resp, 'id="contact"')
        self.assertIn('/privacy/', self.client.get('/sitemap.xml').content.decode())
        signup = self.client.get(reverse('signup')).content.decode()
        self.assertIn(reverse('terms'), signup)
        self.assertIn(reverse('privacy'), signup)

    @override_settings(CONTACT_EMAIL='privacy@repodoc.test', LEGAL_JURISDICTION='India')
    def test_legal_pages_use_configured_contact_and_law(self):
        self.assertContains(self.client.get(reverse('privacy')), 'mailto:privacy@repodoc.test')
        self.assertContains(self.client.get(reverse('terms')), 'governed by the laws of India')

    def test_delete_account_needs_password_and_username(self):
        self.client.force_login(self.user)
        draft = make_draft(self.user)
        resp = self.client.post(reverse('delete_account'), {'confirm': 'fay', 'password': 'wrong'})
        self.assertEqual(resp.status_code, 400)
        resp = self.client.post(reverse('delete_account'), {'confirm': 'someone', 'password': 'Str0ng-pass-123'})
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

        resp = self.client.post(reverse('delete_account'), {'confirm': 'FAY', 'password': 'Str0ng-pass-123'})
        self.assertRedirects(resp, reverse('home'))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertFalse(ReadmeDraft.objects.filter(pk=draft.pk).exists())
        self.assertFalse(ReadmeVersion.objects.filter(draft_id=draft.pk).exists())
        self.assertNotIn('_auth_user_id', self.client.session)  # signed out
