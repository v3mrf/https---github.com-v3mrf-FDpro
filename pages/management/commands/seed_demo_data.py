import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from pages.models import NannyListing, Review


class Command(BaseCommand):
    help = 'Create or update 10 clearly labelled fictional nannies and 20 fictional reviews; never create login accounts.'

    @transaction.atomic
    def handle(self, *args, **options):
        pages = Path(__file__).resolve().parents[2]
        data = json.loads((pages / 'demo_data/catalog.json').read_text(encoding='utf-8'))
        for item in data['nannies']:
            if not (pages / 'static' / item['demo_photo']).is_file():
                raise CommandError('Missing generated demo portrait: ' + item['demo_photo'])
            defaults = {key: value for key, value in item.items() if key != 'reviews'}
            defaults.update(is_published=True, is_demo=True)
            nanny, _ = NannyListing.objects.update_or_create(
                is_demo=True, demo_photo=item['demo_photo'], defaults=defaults,
            )
            for review in item['reviews']:
                if not (pages / 'static' / review['demo_photo']).is_file():
                    raise CommandError('Missing generated reviewer portrait.')
                Review.objects.update_or_create(
                    nanny=nanny, is_demo=True, author_name=review['author_name'],
                    defaults={**review, 'is_approved': True},
                )
        self.stdout.write(self.style.SUCCESS('Saved 10 fictional nannies and 20 labelled demo reviews. No real users or existing services changed.'))
