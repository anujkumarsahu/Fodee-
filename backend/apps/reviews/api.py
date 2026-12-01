from rest_framework import mixins, serializers, viewsets
from rest_framework.permissions import SAFE_METHODS, AllowAny, IsAuthenticated

from apps.billing.models import Bill
from apps.system.models import Role

from .models import Review


class ReviewSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="customer.full_name", read_only=True)

    class Meta:
        model = Review
        fields = ["id", "restaurant", "bill", "rating", "comment", "author", "created_at"]
        read_only_fields = ["restaurant"]

    def validate_bill(self, bill):
        user = self.context["request"].user
        if bill.customer_id != user.id or bill.status != Bill.Status.PAID:
            raise serializers.ValidationError("You can only review a restaurant you have paid at.")
        return bill


class ReviewViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = ReviewSerializer
    queryset = Review.objects.select_related("customer")
    filterset_fields = ["restaurant"]

    def get_permissions(self):
        return [AllowAny()] if self.request.method in SAFE_METHODS else [IsAuthenticated()]

    def perform_create(self, serializer):
        if self.request.user.role != Role.CUSTOMER:
            raise serializers.ValidationError("Only customers can review.")
        bill = serializer.validated_data["bill"]
        serializer.save(customer=self.request.user, restaurant=bill.branch.restaurant)
