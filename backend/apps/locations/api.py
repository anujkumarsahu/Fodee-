from rest_framework import serializers, viewsets

from common.permissions import IsPlatformAdminOrReadOnly

from .models import City


class CitySerializer(serializers.ModelSerializer):
    class Meta:
        model = City
        fields = [
            "id", "name", "slug", "state", "country_code", "country_name", "currency_code",
            "timezone", "language", "tax_rate_percent", "payment_provider", "is_active",
        ]


class CityViewSet(viewsets.ModelViewSet):
    """Cities are configuration. Public read; admin write. Phoenix and Ranchi are independent records."""

    serializer_class = CitySerializer
    permission_classes = [IsPlatformAdminOrReadOnly]
    queryset = City.objects.all()
    search_fields = ["name", "state", "country_name"]
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.is_authenticated and user.role in ("super_admin", "admin"):
            return qs
        return qs.filter(is_active=True)

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
