from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('u/<str:username>/', views.user_repos, name='user_repos'),
    path('r/<str:owner>/<str:name>/', views.repo_detail, name='repo_detail'),
    path('r/<str:owner>/<str:name>/generate/', views.start_draft, name='start_draft'),
    path('draft/<int:pk>/', views.draft_detail, name='draft_detail'),
    path('draft/<int:pk>/questions/', views.draft_questions, name='draft_questions'),
    path('draft/<int:pk>/refine/', views.refine_draft, name='refine_draft'),
    path('draft/<int:pk>/template/', views.retemplate_draft, name='retemplate_draft'),
    path('draft/<int:pk>/delete/', views.delete_draft, name='delete_draft'),
    path('draft/<int:pk>/v/<int:number>/download/', views.download_version, name='download_version'),
]
