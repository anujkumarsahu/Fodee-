from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import generics, serializers, status, viewsets
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.customers.models import CustomerProfile
from common.permissions import PLATFORM_ADMIN_ROLES, IsPlatformAdmin

from .accounts import send_verification_email  # noqa: E402
from .models import AuditLog, Role, User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "full_name", "mobile", "role", "is_active", "email_verified", "date_joined_at"]
        read_only_fields = ["id", "email", "role", "is_active", "email_verified"]

    date_joined_at = serializers.DateTimeField(source="created_at", read_only=True)


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)
    city = serializers.SlugField(required=False, write_only=True)
    accept_terms = serializers.BooleanField(write_only=True)
    marketing_consent = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model = User
        fields = ["email", "full_name", "mobile", "password", "confirm_password", "city", "accept_terms", "marketing_consent"]

    def validate_city(self, slug):
        from apps.locations.models import City

        city = City.objects.filter(slug=slug, is_active=True).first()
        if city is None:
            raise serializers.ValidationError("Unknown or inactive city.")
        return city

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_accept_terms(self, value):
        if not value:
            raise serializers.ValidationError("You must accept the terms and conditions.")
        return value

    def validate(self, attrs):
        if attrs["password"] != attrs.pop("confirm_password"):
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(attrs["password"])
        return attrs

    @transaction.atomic
    def create(self, data):
        city = data.pop("city", None)
        consent = data.pop("marketing_consent", False)
        data.pop("accept_terms", None)
        password = data.pop("password")
        user = User.objects.create_user(password=password, role=Role.CUSTOMER, **data)
        CustomerProfile.objects.create(user=user, preferred_city=city, marketing_consent=consent)
        transaction.on_commit(lambda: send_verification_email(user))
        return user


class RegisterView(generics.CreateAPIView):
    """Public customer registration. Restaurant accounts are created by Fodee admins."""

    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "register"

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = ser.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


class AdminUserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "mobile", "role", "is_active", "password"]

    def validate_email(self, value):
        value = value.strip().lower()
        clash = User.objects.filter(email__iexact=value)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_role(self, value):
        actor = self.context["request"].user
        if value in PLATFORM_ADMIN_ROLES and actor.role != Role.SUPER_ADMIN:
            raise serializers.ValidationError("Only a super admin can assign administrator roles.")
        return value

    def create(self, data):
        password = data.pop("password", None)
        if password:
            validate_password(password)
        user = User.objects.create_user(password=password, **data)
        AuditLog.record(self.context["request"].user, "user.created", user, {"role": user.role})
        return user

    def update(self, instance, data):
        password = data.pop("password", None)
        old_role = instance.role
        for k, v in data.items():
            setattr(instance, k, v)
        if password:
            validate_password(password)
            instance.set_password(password)
        instance.save()
        if old_role != instance.role:
            AuditLog.record(self.context["request"].user, "user.role_changed", instance, {"from": old_role, "to": instance.role})
        return instance


class UserAdminViewSet(viewsets.ModelViewSet):
    """User and permission management for Fodee administrators."""

    permission_classes = [IsPlatformAdmin]
    serializer_class = AdminUserSerializer
    queryset = User.objects.all().order_by("-id")
    filterset_fields = ["role", "is_active"]
    search_fields = ["email", "full_name"]

    def get_queryset(self):
        qs = super().get_queryset()
        # Only a super admin may even see other administrators.
        if self.request.user.role != Role.SUPER_ADMIN:
            qs = qs.exclude(role__in=PLATFORM_ADMIN_ROLES)
        return qs

    def perform_destroy(self, instance):
        instance.is_active = False  # deactivate, never delete users tied to financial history
        instance.save(update_fields=["is_active"])
        AuditLog.record(self.request.user, "user.deactivated", instance)


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = ["id", "actor_email", "action", "entity_type", "entity_id", "changes", "created_at"]


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsPlatformAdmin]
    serializer_class = AuditLogSerializer
    queryset = AuditLog.objects.all()
    filterset_fields = ["action", "entity_type"]


class DashboardView(APIView):
    """Admin dashboard metrics (spec 8.1)."""

    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        from django.db.models import Count, Sum

        from apps.customers.models import StudentVerification
        from apps.payments.models import PaymentTransaction as P
        from apps.restaurants.models import Restaurant
        from apps.settlements.models import SettlementBatch, SettlementDetail
        from common.money import q

        city = request.query_params.get("city")
        pays = P.objects.all()
        if city:
            pays = pays.filter(bill__branch__city__slug=city)
        ok = pays.filter(status__in=[P.Status.SUCCESSFUL, P.Status.PARTIALLY_REFUNDED, P.Status.REFUNDED])
        sd = SettlementDetail.objects.all()
        if city:
            sd = sd.filter(branch__city__slug=city)
        bills = ok.aggregate(vol=Sum("amount"), disc=Sum("bill__discount_total"), n=Count("id"))
        fees = sd.aggregate(fee=Sum("fodee_fee"))["fee"]
        return Response({
            "customers": User.objects.filter(role=Role.CUSTOMER).count(),
            "active_customers": User.objects.filter(role=Role.CUSTOMER, is_active=True).count(),
            "verified_students": StudentVerification.objects.filter(status="approved").values("user").distinct().count(),
            "restaurants": Restaurant.objects.alive().count(),
            "active_restaurants": Restaurant.objects.alive().filter(status="approved").count(),
            "pending_restaurant_approvals": Restaurant.objects.alive().filter(status="pending").count(),
            "dining_transactions": bills["n"] or 0,
            "payment_volume": str(q(bills["vol"] or 0)),
            "total_discounts": str(q(bills["disc"] or 0)),
            "fodee_revenue": str(q(fees or 0)),
            "pending_settlements": SettlementBatch.objects.filter(status__in=["pending", "processing"]).count(),
            "failed_payments": pays.filter(status=P.Status.FAILED).count(),
        })


@api_view(["GET"])
@permission_classes([AllowAny])
@authentication_classes([])
@throttle_classes([])
def ping(request):
    """Cheapest liveness check: no database access, so an uptime monitor can keep a free host awake without waking the database."""
    return Response({"status": "ok"})


@api_view(["GET"])
@permission_classes([AllowAny])
@authentication_classes([])
@throttle_classes([])
def health(request):
    """Liveness + database readiness for load balancers and Docker healthchecks. Reveals nothing sensitive."""
    from django.db import connection

    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
    except Exception:  # noqa: BLE001
        return Response({"status": "degraded", "database": "down"}, status=503)
    return Response({"status": "ok", "database": "up"})
