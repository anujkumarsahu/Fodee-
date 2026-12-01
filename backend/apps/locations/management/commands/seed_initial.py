"""Seed launch cities and the default commission rule. Safe to run repeatedly."""
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.locations.models import City
from apps.settlements.models import ServiceChargeRule

CITIES = [
    dict(slug="phoenix", name="Phoenix", state="Arizona", country_code="US", country_name="United States",
         currency_code="USD", timezone="America/Phoenix", language="en", tax_rate_percent=Decimal("8.60"),
         payment_provider=settings.FODEE_US_PAYMENT_PROVIDER),
    dict(slug="ranchi", name="Ranchi", state="Jharkhand", country_code="IN", country_name="India",
         currency_code="INR", timezone="Asia/Kolkata", language="en", tax_rate_percent=Decimal("5.00"),
         payment_provider=settings.FODEE_IN_PAYMENT_PROVIDER, is_active=False),  # opened when the Ranchi expansion phase starts
]


class Command(BaseCommand):
    help = "Create Phoenix (active) and Ranchi (inactive until expansion) plus a default service charge rule."

    def handle(self, *args, **opts):
        for c in CITIES:
            obj, created = City.objects.update_or_create(slug=c["slug"], defaults={k: v for k, v in c.items() if k != "slug"})
            self.stdout.write(f"{'Created' if created else 'Updated'} city {obj}")
        if not ServiceChargeRule.objects.filter(restaurant__isnull=True).exists():
            ServiceChargeRule.objects.create(percentage=Decimal("10.00"), basis="discounted_subtotal")
            self.stdout.write("Created default 10% service charge rule (placeholder pending business approval)")
