from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.notifications.services import notify
from apps.system.models import AuditLog
from common.exceptions import DomainError
from common.permissions import PLATFORM_ADMIN_ROLES, IsPlatformAdmin

from .models import StudentVerification, is_verified_student


class StudentVerificationSerializer(serializers.ModelSerializer):
    # Reviewers need to see who applied. Only platform admins can list other people's records (see get_queryset).
    applicant_name = serializers.CharField(source="user.full_name", read_only=True)
    applicant_email = serializers.EmailField(source="user.email", read_only=True)
    is_active = serializers.SerializerMethodField()

    def get_is_active(self, obj):  # approved AND not expired
        return obj.status == StudentVerification.Status.APPROVED and (obj.expires_at is None or obj.expires_at > timezone.now())

    class Meta:
        model = StudentVerification
        fields = [
            "id", "method", "institution", "university_email", "student_id_reference", "status",
            "submitted_at", "reviewed_at", "expires_at", "rejection_reason",
            "applicant_name", "applicant_email", "is_active",
        ]
        read_only_fields = ["id", "applicant_name", "applicant_email", "is_active", "status", "submitted_at", "reviewed_at", "expires_at", "rejection_reason"]

    def validate(self, attrs):
        method = attrs.get("method")
        if method == StudentVerification.Method.UNIVERSITY_EMAIL and not attrs.get("university_email"):
            raise serializers.ValidationError({"university_email": "Required for university email verification."})
        if method == StudentVerification.Method.STUDENT_ID and not attrs.get("student_id_reference"):
            raise serializers.ValidationError({"student_id_reference": "Required for student ID verification."})
        user = self.context["request"].user
        taken = StudentVerification.objects.exclude(user=user).exclude(status="rejected")
        uemail, sid = attrs.get("university_email", "").strip(), attrs.get("student_id_reference", "").strip()
        if uemail and taken.filter(university_email__iexact=uemail).exists():
            raise serializers.ValidationError({"university_email": "This university email is already used by another account."})
        if sid and taken.filter(student_id_reference__iexact=sid, institution__iexact=attrs.get("institution", "").strip()).exists():
            raise serializers.ValidationError({"student_id_reference": "This student ID is already used by another account."})
        return attrs


class StudentVerificationViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Customers submit; Fodee admins approve or reject. Student discounts need an approved record."""

    serializer_class = StudentVerificationSerializer
    permission_classes = [IsAuthenticated]
    queryset = StudentVerification.objects.all()
    filterset_fields = ["status"]
    action_throttle_scopes = {"create": "sensitive"}

    def get_queryset(self):
        qs = super().get_queryset().select_related("user")
        if self.request.user.role in PLATFORM_ADMIN_ROLES:
            return qs
        return qs.filter(user=self.request.user)

    def perform_create(self, serializer):
        if StudentVerification.objects.filter(user=self.request.user, status="pending").exists():
            raise DomainError("You already have a verification waiting for review.", "already_pending")
        if is_verified_student(self.request.user):
            raise DomainError("Your student verification is still active. You can reapply after it expires.", "already_verified")
        serializer.save(user=self.request.user)

    @action(detail=False, methods=["get"])
    def status(self, request):
        return Response({"verified": is_verified_student(request.user)})

    @action(detail=True, methods=["post"], permission_classes=[IsPlatformAdmin])
    def approve(self, request, pk=None):
        v = self.get_object()
        if v.status != StudentVerification.Status.PENDING:
            raise DomainError("Only pending verifications can be approved.", "not_pending")
        v.status, v.reviewed_at, v.reviewed_by = StudentVerification.Status.APPROVED, timezone.now(), request.user
        years = int(request.data.get("valid_years", 1))
        v.expires_at = timezone.now() + timezone.timedelta(days=365 * years)
        v.save()
        AuditLog.record(request.user, "student.approved", v)
        notify(v.user, "Student discounts unlocked", "Your student verification was approved. Extra student discounts now apply when you pay through Fodee.")
        return Response(self.get_serializer(v).data)

    @action(detail=True, methods=["post"], permission_classes=[IsPlatformAdmin])
    def reject(self, request, pk=None):
        v = self.get_object()
        if v.status != StudentVerification.Status.PENDING:
            raise DomainError("Only pending verifications can be rejected.", "not_pending")
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            raise DomainError("A rejection reason is required.", "reason_required")
        v.status, v.reviewed_at, v.reviewed_by, v.rejection_reason = StudentVerification.Status.REJECTED, timezone.now(), request.user, reason[:255]
        v.save()
        AuditLog.record(request.user, "student.rejected", v, {"reason": reason})
        notify(v.user, "Student verification not approved", f"Reason: {reason}. You can submit again with different details.")
        return Response(self.get_serializer(v).data)
