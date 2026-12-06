"""Small fixed-window rate limits stored in Django's cache (shared across web workers)."""
import time

from django.conf import settings
from django.core.cache import cache


def client_ip(request):
    if settings.TRUST_X_FORWARDED_FOR:
        real = request.META.get('HTTP_X_REAL_IP', '').strip()   # set by Vercel and most proxies
        if real:
            return real
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
        if forwarded:
            return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', 'unknown')


def hit(bucket, ident, limit, window):
    """Count one event. Returns (allowed, seconds_until_reset)."""
    if limit <= 0:
        return True, 0
    now = int(time.time())
    start = now - now % window
    key = f'rl:{bucket}:{ident}:{start}'
    cache.add(key, 0, timeout=window + 5)
    try:
        count = cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.set(key, 1, timeout=window + 5)
        count = 1
    return count <= limit, start + window - now


def peek(bucket, ident, window):
    now = int(time.time())
    return cache.get(f'rl:{bucket}:{ident}:{now - now % window}', 0)


def ai_action_allowed(request, cost=1):
    """AI calls spend the site's API quota, so each user gets a budget per hour."""
    user = request.user
    if user.is_staff:
        return True, 0
    allowed, wait = True, 0
    for _ in range(cost):
        allowed, wait = hit('ai', user.pk, settings.AI_ACTIONS_PER_HOUR, 3600)
    return allowed, wait


def ai_actions_left(user):
    if user.is_staff:
        return None
    return max(0, settings.AI_ACTIONS_PER_HOUR - peek('ai', user.pk, 3600))
