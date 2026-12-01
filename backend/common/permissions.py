"""Backend-enforced RBAC. The frontend never decides who may do what."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.system.models import Role

PLATFORM_ADMIN_ROLES = {Role.SUPER_ADMIN, Role.ADMIN}
RESTAURANT_ROLES = {Role.RESTAURANT_OWNER, Role.RESTAURANT_STAFF}


def is_platform_admin(user):
    return bool(user and user.is_authenticated and user.role in PLATFORM_ADMIN_ROLES)


def manageable_restaurant_ids(user):
    """Restaurants whose private data this user may touch (None means all of them)."""
    from apps.restaurants.models import Restaurant, RestaurantStaff

    if is_platform_admin(user):
        return None
    ids = set(Restaurant.objects.filter(owner=user).values_list("id", flat=True))
    ids |= set(RestaurantStaff.objects.filter(user=user, is_active=True).values_list("restaurant_id", flat=True))
    return ids


class IsPlatformAdmin(BasePermission):
    def has_permission(self, request, view):
        return is_platform_admin(request.user)


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and request.user.role == Role.SUPER_ADMIN)


class IsPlatformAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return is_platform_admin(request.user)


class IsRestaurantUser(BasePermission):
    """Admins, restaurant owners and restaurant staff."""

    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and (u.role in PLATFORM_ADMIN_ROLES or u.role in RESTAURANT_ROLES))


class IsFinanceOrAdmin(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and (u.role in PLATFORM_ADMIN_ROLES or u.role == Role.FINANCE_MANAGER))


class IsMarketingOrAdmin(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and (u.role in PLATFORM_ADMIN_ROLES or u.role == Role.MARKETING_MANAGER))
