"""Copy everything from the old db.sqlite3 into the current (PostgreSQL) database.

    python manage.py migrate        # create the tables in PostgreSQL first
    python manage.py import_sqlite

Users (with their passwords), repositories, drafts and versions are copied. Run it once,
on an empty PostgreSQL database.
"""
from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import connections

from core.models import ReadmeDraft, ReadmeVersion, Repository


class Command(BaseCommand):
    help = 'Copy data from the old SQLite file into the database configured by DATABASE_URL.'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='import even if the target already has data')

    def handle(self, *args, **opts):
        if 'sqlite' not in settings.DATABASES:
            raise CommandError('Set DATABASE_URL in .env to your PostgreSQL database first '
                               '(and keep db.sqlite3 in the project folder).')
        target = connections['default']
        if target.vendor == 'sqlite':
            raise CommandError('DATABASE_URL points at SQLite; nothing to import.')
        existing = Repository.objects.count() + ReadmeDraft.objects.count()
        if existing and not opts['force']:
            raise CommandError(f'The {target.vendor} database already has {existing} rows. '
                               'Use --force to import anyway (may fail on duplicates).')

        from django.contrib.auth import get_user_model
        from django.core import serializers
        from django.db import transaction

        # Serialize in memory as UTF-8 (dumpdata to a file breaks on emoji under Windows code pages).
        self.stdout.write('Reading db.sqlite3 ...')
        sources = [get_user_model(), Repository, ReadmeDraft, ReadmeVersion]
        data = serializers.serialize('json', [obj for model in sources
                                              for obj in model.objects.using('sqlite').order_by('pk')])
        self.stdout.write(f'Writing to {target.vendor} ...')
        with transaction.atomic(using='default'):
            for obj in serializers.deserialize('json', data, using='default'):
                obj.save(using='default')

        # The rows keep their original ids; move PostgreSQL's id counters past them.
        from django.core.management.color import no_style
        sql = target.ops.sequence_reset_sql(no_style(), [get_user_model(), Repository, ReadmeDraft, ReadmeVersion])
        with target.cursor() as cur:
            for stmt in sql:
                cur.execute(stmt)

        self.stdout.write(self.style.SUCCESS(
            f'Imported {get_user_model().objects.count()} users, {Repository.objects.count()} repositories, '
            f'{ReadmeDraft.objects.count()} drafts and {ReadmeVersion.objects.count()} versions.'))
