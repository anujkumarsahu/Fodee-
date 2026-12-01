from django.db import transaction
from django.db.models import Q
from rest_framework import serializers

from apps.restaurants.models import Restaurant
from common.scoping import RestaurantScopedViewSet, assert_can_manage_branch
from common.validation import UniqueNameMixin

from .models import MenuCategory, MenuItem, MenuPriceHistory

PUBLIC_BRANCH = Q(branch__is_active=True, branch__is_deleted=False, branch__restaurant__status=Restaurant.Status.APPROVED)


class MenuCategorySerializer(UniqueNameMixin, serializers.ModelSerializer):
    unique_name_scope = ('branch',)
    unique_name_label = "category"

    class Meta:
        model = MenuCategory
        fields = ["id", "branch", "name", "sort_order", "is_active"]

    def validate_branch(self, branch):
        assert_can_manage_branch(self.context["request"].user, branch)
        return branch


class MenuItemSerializer(UniqueNameMixin, serializers.ModelSerializer):
    unique_name_scope = ('category',)
    unique_name_label = "menu item"

    branch = serializers.IntegerField(source="category.branch_id", read_only=True)
    currency = serializers.CharField(source="category.branch.city.currency_code", read_only=True)

    class Meta:
        model = MenuItem
        fields = [
            "id", "category", "branch", "name", "description", "price", "currency", "image",
            "is_available", "is_alcohol", "dietary_info",
        ]

    def validate_category(self, category):
        assert_can_manage_branch(self.context["request"].user, category.branch)
        return category

    @transaction.atomic
    def create(self, data):
        item = super().create(data)
        MenuPriceHistory.objects.create(item=item, old_price=None, new_price=item.price)
        return item

    @transaction.atomic
    def update(self, instance, data):
        old = instance.price
        item = super().update(instance, data)
        if item.price != old:
            MenuPriceHistory.objects.create(item=item, old_price=old, new_price=item.price)
        return item


class MenuCategoryViewSet(RestaurantScopedViewSet):
    serializer_class = MenuCategorySerializer
    queryset = MenuCategory.objects.select_related("branch__restaurant")
    restaurant_path = "branch__restaurant"
    public_q = PUBLIC_BRANCH & Q(is_active=True)
    filterset_fields = ["branch", "is_active"]


class MenuItemViewSet(RestaurantScopedViewSet):
    serializer_class = MenuItemSerializer
    queryset = MenuItem.objects.select_related("category__branch__city", "category__branch__restaurant")
    restaurant_path = "category__branch__restaurant"
    public_q = Q(category__branch__is_active=True, category__branch__is_deleted=False,
                 category__branch__restaurant__status=Restaurant.Status.APPROVED, category__is_active=True)
    filterset_fields = {"category": ["exact"], "category__branch": ["exact"], "is_available": ["exact"]}
    search_fields = ["name", "description"]
