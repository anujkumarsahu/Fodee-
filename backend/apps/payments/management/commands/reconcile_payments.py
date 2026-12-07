from django.core.management.base import BaseCommand

from apps.payments.services import reconcile_pending


class Command(BaseCommand):
    help = "Settle payments whose provider webhook is late or lost by asking the provider directly. Safe to run every minute."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=200)

    def handle(self, *args, **opts):
        self.stdout.write(str(reconcile_pending(opts["limit"])))
