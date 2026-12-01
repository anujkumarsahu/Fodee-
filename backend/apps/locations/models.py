from decimal import Decimal

from django.db import models

from common.models import TimeStampedModel


class City(TimeStampedModel):
    """A launch city. Currency, timezone, tax and payment provider are data, never code."""

    name = models.CharField(max_length=100)
    state = models.CharField(max_length=100, blank=True)
    country_code = models.CharField(max_length=2, help_text="ISO 3166-1 alpha-2")
    country_name = models.CharField(max_length=100)
    currency_code = models.CharField(max_length=3)
    timezone = models.CharField(max_length=64)
    language = models.CharField(max_length=10, default="en")
    tax_rate_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    payment_provider = models.CharField(max_length=32, default="mock")
    slug = models.SlugField(unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "cities"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["name", "state", "country_code"], name="uniq_city")]

    def __str__(self):
        return f"{self.name}, {self.country_code}"
