from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse


class PublicPagesSitemap(Sitemap):
    """Only public pages: everything else needs an account and is marked noindex."""
    changefreq = 'weekly'
    protocol = 'http' if settings.DEBUG else 'https'

    def items(self):
        return ['home', 'signup', 'privacy', 'terms']

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        return {'home': 1.0, 'signup': 0.6}.get(item, 0.3)
