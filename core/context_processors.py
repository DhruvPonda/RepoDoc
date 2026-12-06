from django.conf import settings

from .services.ai import ai_configured, key_status
from .services.render import PREVIEW_THEMES, pygments_css


def app_settings(request):
    return {
        'ai_enabled': ai_configured(),
        'ai_model': settings.GROQ_MODEL,
        'ai_keys': key_status(),
        'preview_themes': {k: v[0] for k, v in PREVIEW_THEMES.items()},
        'pygments_css': pygments_css(),
    }
