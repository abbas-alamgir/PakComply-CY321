"""python manage.py load_rulebook [--check] [--seed-dir PATH]"""
from django.core.management.base import BaseCommand, CommandError

from apps.compliance.rulebook import RulebookError, load_rulebook


class Command(BaseCommand):
    help = 'Validate and load the rulebook, tests, controls, questionnaire and reference data from backend/seed/.'

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true',
                            help='Validate and report what would change, without saving anything.')
        parser.add_argument('--seed-dir', default=None, help='Directory holding the seed YAML files.')

    def handle(self, *args, **options):
        try:
            report = load_rulebook(options['seed_dir'], dry_run=options['check'])
        except RulebookError as exc:
            raise CommandError(str(exc)) from exc

        prefix = 'Would load' if options['check'] else 'Loaded'
        self.stdout.write(f'{prefix} framework version {report.framework_version}'
                          + (' (new revision)' if report.revision_bumped else ' (unchanged)'))
        for kind, c in report.counts.items():
            self.stdout.write(f"  {kind:<20} created {c['created']:>3}  updated {c['updated']:>3}  "
                              f"unchanged {c['unchanged']:>3}  deactivated {c['deactivated']:>3}")
        if not report.changed:
            self.stdout.write(self.style.SUCCESS('Nothing changed.'))
        elif options['check']:
            self.stdout.write(self.style.WARNING('Dry run: nothing was saved.'))
        else:
            self.stdout.write(self.style.SUCCESS('Rulebook loaded.'))
