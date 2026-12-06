from django.contrib.auth import views as auth_views
from django.contrib.sitemaps.views import sitemap
from django.urls import path, reverse_lazy

from . import views
from .sitemaps import PublicPagesSitemap

urlpatterns = [
    path('', views.home, name='home'),

    # Accounts
    path('signup/', views.signup, name='signup'),
    path('login/', views.LoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('account/', views.account, name='account'),
    path('account/delete/', views.delete_account, name='delete_account'),
    path('password-reset/', auth_views.PasswordResetView.as_view(
        success_url=reverse_lazy('password_reset_done')), name='password_reset'),
    path('password-reset/sent/', auth_views.PasswordResetDoneView.as_view(), name='password_reset_done'),
    path('password-reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        success_url=reverse_lazy('password_reset_complete')), name='password_reset_confirm'),
    path('password-reset/done/', auth_views.PasswordResetCompleteView.as_view(), name='password_reset_complete'),

    # App
    path('u/<str:username>/', views.user_repos, name='user_repos'),
    path('r/<str:owner>/<str:name>/', views.repo_detail, name='repo_detail'),
    path('r/<str:owner>/<str:name>/generate/', views.start_draft, name='start_draft'),
    path('draft/<int:pk>/', views.draft_detail, name='draft_detail'),
    path('draft/<int:pk>/questions/', views.draft_questions, name='draft_questions'),
    path('draft/<int:pk>/refine/', views.refine_draft, name='refine_draft'),
    path('draft/<int:pk>/template/', views.retemplate_draft, name='retemplate_draft'),
    path('draft/<int:pk>/delete/', views.delete_draft, name='delete_draft'),
    path('draft/<int:pk>/v/<int:number>/download/', views.download_version, name='download_version'),

    # Legal
    path('privacy/', views.legal_page, {'page': 'privacy'}, name='privacy'),
    path('terms/', views.legal_page, {'page': 'terms'}, name='terms'),

    # Search engines
    path('robots.txt', views.robots_txt, name='robots_txt'),
    path('sitemap.xml', sitemap, {'sitemaps': {'pages': PublicPagesSitemap}}, name='sitemap'),
]
