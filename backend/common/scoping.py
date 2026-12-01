"""Object-level scoping: restaurant users must never reach another restaurant's private data."""
from django.db.models import Q
from rest_framework import serializers, viewsets
from rest_framework.permissions import SAFE_METHODS, AllowAny

from apps.system.models import Role
from common.permissions import IsRestaurantUser, is_platform_admin, manageable_restaurant_ids


def is_restaurant_side(user):
    return bool(user and user.is_authenticated and (is_platform_admin(user) or user.role in (Role.RESTAURANT_OWNER, Role.RESTAURANT_STAFF)))


def scope_by_restaurant(qs, user, path):
    ids = manageable_restaurant_ids(user)
    return qs if ids is None else qs.filter(**{f"{path}__in": ids})


def assert_can_manage_restaurant(user, restaurant):
    ids = manageable_restaurant_ids(user)
    if ids is not None and restaurant.id not in ids:
        raise serializers.ValidationError("You cannot manage this restaurant.")


def assert_can_manage_branch(user, branch):
    assert_can_manage_restaurant(user, branch.restaurant)


class RestaurantScopedViewSet(viewsets.ModelViewSet):
    """Public (approved only) reads for everyone; scoped reads and all writes for restaurant users.

    Subclasses set:
      restaurant_path - ORM path from the model to the restaurant (e.g. "branch__restaurant")
      public_q        - Q selecting rows that are publicly visible
    """

    restaurant_path = "restaurant"
    public_q = Q()
    read_public = True

    def get_permissions(self):
        if self.request.method in SAFE_METHODS and self.read_public:
            return [AllowAny()]
        return [IsRestaurantUser()]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        want_public = self.request.query_params.get("scope") == "public"
        if is_restaurant_side(user) and not want_public:
            return scope_by_restaurant(qs, user, self.restaurant_path)
        return qs.filter(self.public_q)
