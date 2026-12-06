from django.conf import settings

from . import ratelimit
from .services.ai import ai_configured, key_status, models_in_use
from .services.render import PREVIEW_THEMES, pygments_css


def app_settings(request):
    site_url = settings.SITE_URL or request.build_absolute_uri('/').rstrip('/')
    user = getattr(request, 'user', None)
    staff = bool(user and user.is_authenticated and user.is_staff)
    return {
        'site_url': site_url,
        'canonical_url': site_url + request.path,
        'site_name': settings.SITE_NAME,
        'ai_enabled': ai_configured(),
        # Provider/key details are operational information: only staff see them.
        'show_ai_status': staff,
        'ai_models': models_in_use() if staff else [],
        'ai_keys': key_status() if staff else [],
        'ai_actions_left': ratelimit.ai_actions_left(user) if user and user.is_authenticated else None,
        'ai_actions_per_hour': settings.AI_ACTIONS_PER_HOUR,
        'preview_themes': {k: v[0] for k, v in PREVIEW_THEMES.items()},
        'pygments_css': pygments_css(),
    }
