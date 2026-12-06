from django.contrib import admin

from .models import ReadmeDraft, ReadmeVersion, Repository


@admin.register(Repository)
class RepositoryAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'language', 'stars', 'fetched_at')
    search_fields = ('full_name', 'description')


class VersionInline(admin.TabularInline):
    model = ReadmeVersion
    extra = 0
    fields = ('number', 'template', 'change_request', 'created_at')
    readonly_fields = fields


@admin.register(ReadmeDraft)
class ReadmeDraftAdmin(admin.ModelAdmin):
    list_display = ('repo', 'owner', 'template', 'status', 'offline', 'created_at')
    list_filter = ('template', 'status', 'offline')
    search_fields = ('repo__full_name', 'owner__username', 'owner__email')
    inlines = [VersionInline]
