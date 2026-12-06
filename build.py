"""Vercel build step (see vercel.json "buildCommand").

Runs once per deployment, with the project's environment variables available:
  1. apply database migrations to the production database,
  2. create the cache table used for rate limits,
  3. collect static files for the CDN.
"""
import os
import sys

import django
from django.core.management import call_command


def main():
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'repodoc.settings')
    django.setup()
    for label, cmd, kwargs in (
        ('Applying database migrations', 'migrate', {'interactive': False}),
        ('Creating cache table', 'createcachetable', {}),
        ('Collecting static files', 'collectstatic', {'interactive': False, 'verbosity': 0}),
    ):
        print(f'==> {label}', flush=True)
        call_command(cmd, **kwargs)
    print('==> Build finished', flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:  # make the reason obvious in Vercel's build log
        print(f'BUILD FAILED: {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
        raise
