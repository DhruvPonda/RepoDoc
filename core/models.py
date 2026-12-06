from django.conf import settings
from django.db import models


class Repository(models.Model):
    """A GitHub repository we have fetched, plus the snapshot used for analysis."""

    owner = models.CharField(max_length=100)
    name = models.CharField(max_length=200)
    full_name = models.CharField(max_length=301, unique=True)
    description = models.TextField(blank=True)
    html_url = models.URLField(blank=True)
    default_branch = models.CharField(max_length=100, default='main')
    stars = models.PositiveIntegerField(default=0)
    forks = models.PositiveIntegerField(default=0)
    language = models.CharField(max_length=60, blank=True)
    original_readme = models.TextField(blank=True)
    readme_path = models.CharField(max_length=200, blank=True)
    # Everything collected for the AI: metadata, file tree, key file contents.
    context = models.JSONField(default=dict)
    fetched_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fetched_at']
        verbose_name_plural = 'repositories'

    def __str__(self):
        return self.full_name


class ReadmeDraft(models.Model):
    """One README-writing session for a repo: template, requirements, Q&A, versions."""

    STATUS_QUESTIONS = 'questions'
    STATUS_READY = 'ready'
    STATUS_CHOICES = [(STATUS_QUESTIONS, 'Waiting for answers'), (STATUS_READY, 'Ready')]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='drafts',
                              null=True, blank=True)
    repo = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name='drafts')
    template = models.CharField(max_length=40)
    sections = models.JSONField(default=list)
    instructions = models.TextField(blank=True)
    analysis = models.JSONField(default=dict)
    questions = models.JSONField(default=list)
    answers = models.JSONField(default=dict)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_READY)
    offline = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.repo.full_name} ({self.template})'

    @property
    def latest(self):
        return self.versions.order_by('-number').first()


class ReadmeVersion(models.Model):
    """A generated README. Version 1 comes from the analysis; later ones from change requests."""

    draft = models.ForeignKey(ReadmeDraft, on_delete=models.CASCADE, related_name='versions')
    number = models.PositiveIntegerField()
    content = models.TextField()
    template = models.CharField(max_length=40)
    change_request = models.TextField(blank=True)
    change_summary = models.JSONField(default=list)
    model = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['number']
        unique_together = [('draft', 'number')]

    def __str__(self):
        return f'{self.draft} v{self.number}'
