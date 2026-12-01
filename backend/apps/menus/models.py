from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower

from common.models import TimeStampedModel


def validate_image(file):
    from django.conf import settings

    if file.size > settings.IMAGE_UPLOAD_MAX_BYTES:
        raise ValidationError("Image is larger than 5 MB.")
    content_type = getattr(file, "content_type", None)
    if content_type and content_type not in settings.IMAGE_UPLOAD_ALLOWED_TYPES:
        raise ValidationError("Only JPEG, PNG or WebP images are allowed.")


class MenuCategory(TimeStampedModel):
    branch = models.ForeignKey("restaurants.RestaurantBranch", on_delete=models.CASCADE, related_name="menu_categories")
    name = models.CharField(max_length=100)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "menu categories"
        constraints = [models.UniqueConstraint("branch", Lower("name"), name="uniq_menu_category_per_branch")]

    def __str__(self):
        return self.name


class MenuItem(TimeStampedModel):
    category = models.ForeignKey(MenuCategory, on_delete=models.CASCADE, related_name="items")
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    image = models.ImageField(upload_to="menu/", blank=True, validators=[validate_image])
    is_available = models.BooleanField(default=True)
    is_alcohol = models.BooleanField(default=False, help_text="Discount applicability for drinks is decision #6")
    dietary_info = models.CharField(max_length=150, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint("category", Lower("name"), name="uniq_menu_item_per_category_ci"),
        ]
        ordering = ["category__sort_order", "name"]

    def __str__(self):
        return self.name


class MenuPriceHistory(models.Model):
    item = models.ForeignKey(MenuItem, on_delete=models.CASCADE, related_name="price_history")
    old_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    new_price = models.DecimalField(max_digits=10, decimal_places=2)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at"]
