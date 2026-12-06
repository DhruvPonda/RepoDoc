from django.core.files.storage import FileSystemStorage
from whitenoise.storage import CompressedManifestStaticFilesStorage


class ResilientStaticFilesStorage(CompressedManifestStaticFilesStorage):
    """Compressed, cache-busted static files (WhiteNoise), but never a 500 page because of them.

    If the build's manifest (or a file in it) is unavailable at runtime, link the plain file
    name instead of raising. On Vercel the CDN serves /static/ from the build output either way."""
    manifest_strict = False

    def url(self, name, force=False):
        try:
            return super().url(name, force)
        except ValueError:
            return FileSystemStorage.url(self, name)
