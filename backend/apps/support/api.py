from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.notifications.services import notify
from apps.system.models import Role
from common.exceptions import DomainError
from common.permissions import PLATFORM_ADMIN_ROLES

from .models import SupportMessage, SupportTicket

STAFF = PLATFORM_ADMIN_ROLES | {Role.SUPPORT_STAFF}


class MessageSerializer(serializers.ModelSerializer):
    author_email = serializers.EmailField(source="author.email", read_only=True)

    class Meta:
        model = SupportMessage
        fields = ["id", "author_email", "body", "is_internal", "created_at"]
        read_only_fields = ["id", "author_email", "created_at"]


class TicketSerializer(serializers.ModelSerializer):
    messages = serializers.SerializerMethodField()
    number = serializers.CharField(read_only=True)
    sla_breached = serializers.BooleanField(read_only=True)

    def validate_related_bill(self, bill):
        user = self.context["request"].user
        if bill and user.role not in STAFF and bill.customer_id != user.id and bill.branch.restaurant.owner_id != user.id:
            raise serializers.ValidationError("You can only link your own bills.")
        return bill

    class Meta:
        model = SupportTicket
        fields = [
            "id", "number", "category", "subject", "restaurant", "related_bill", "status", "priority", "assigned_to",
            "first_response_due_at", "first_response_at", "due_at", "sla_breached", "resolution_code", "resolution_notes",
            "resolved_at", "satisfaction", "messages", "created_at",
        ]
        read_only_fields = [
            "status", "priority", "assigned_to", "first_response_due_at", "first_response_at", "due_at", "resolution_code",
            "resolution_notes", "resolved_at", "satisfaction",
        ]

    def get_messages(self, obj):
        qs = obj.messages.all()
        if self.context["request"].user.role not in STAFF:
            qs = qs.filter(is_internal=False)  # internal notes are never shown to customers
        return MessageSerializer(qs, many=True).data


class TicketViewSet(viewsets.ModelViewSet):
    serializer_class = TicketSerializer
    permission_classes = [IsAuthenticated]
    queryset = SupportTicket.objects.prefetch_related("messages__author")
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["status", "category"]
    action_throttle_scopes = {"create": "sensitive", "reply": "sensitive"}

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        t = self.get_object()
        if t.status not in ("resolved", "closed"):
            raise DomainError("Only resolved or closed requests can be reopened.", "not_closed")
        t.status, t.resolved_at = SupportTicket.Status.REOPENED, None
        t.set_sla()
        t.save(update_fields=["status", "resolved_at", "first_response_due_at", "due_at"])
        return Response(self.get_serializer(t).data)

    @action(detail=True, methods=["post"])
    def escalate(self, request, pk=None):
        if request.user.role not in STAFF:
            raise DomainError("Only support staff can escalate.", "forbidden")
        t = self.get_object()
        t.status, t.priority = SupportTicket.Status.ESCALATED, SupportTicket.Priority.CRITICAL
        t.set_sla()
        t.save(update_fields=["status", "priority", "first_response_due_at", "due_at"])
        return Response(self.get_serializer(t).data)

    @action(detail=True, methods=["post"])
    def feedback(self, request, pk=None):
        t = self.get_object()
        score = request.data.get("score")
        if t.user_id != request.user.id or t.status not in ("resolved", "closed") or not isinstance(score, int) or not 1 <= score <= 5:
            raise DomainError("Rate a resolved request of yours from 1 to 5.", "bad_feedback")
        t.satisfaction = score
        t.save(update_fields=["satisfaction"])
        return Response(self.get_serializer(t).data)

    def get_queryset(self):
        qs = super().get_queryset()
        return qs if self.request.user.role in STAFF else qs.filter(user=self.request.user)

    def perform_create(self, serializer):

        body = str(self.request.data.get("message") or "").strip()[:5000]
        subject = serializer.validated_data.get("subject", "").strip()
        # double-click / retry guard: the same user cannot open the same request twice within two minutes
        if SupportTicket.objects.filter(user=self.request.user, subject__iexact=subject).exclude(status__in=["resolved", "closed"]).exists():
            raise DomainError("You already have an open request with this subject. We will reply there.", "duplicate_request")
        t = serializer.save(user=self.request.user)
        if t.category in SupportTicket.HIGH_PRIORITY_CATEGORIES:
            t.priority = SupportTicket.Priority.HIGH
        t.set_sla(t.created_at)
        t.save(update_fields=["priority", "first_response_due_at", "due_at"])
        if body:
            SupportMessage.objects.create(ticket=t, author=self.request.user, body=body)

    def partial_update(self, request, *args, **kwargs):
        if request.user.role not in STAFF:
            return Response({"error": {"code": "forbidden", "message": "Only support staff can update tickets."}}, status=403)
        t = self.get_object()
        if "status" in request.data:
            if request.data["status"] not in SupportTicket.Status.values:
                raise DomainError("Unknown status.", "bad_status")
            t.status = request.data["status"]
        if "priority" in request.data:
            if request.data["priority"] not in SupportTicket.Priority.values:
                raise DomainError("Unknown priority.", "bad_priority")
            t.priority = request.data["priority"]
            t.set_sla(t.created_at)
        if "status" in request.data and t.status in ("resolved", "closed"):
            code = str(request.data.get("resolution_code", t.resolution_code)).strip()
            if not code:
                raise DomainError("A resolution code is required to resolve a request.", "resolution_required")
            t.resolution_code, t.resolution_notes = code[:40], str(request.data.get("resolution_notes", t.resolution_notes))[:5000]
            t.resolved_at = t.resolved_at or timezone.now()
        if "assigned_to" in request.data:
            who = request.data["assigned_to"]
            if who in (None, ""):
                t.assigned_to = None
            else:
                from apps.system.models import User

                person = User.objects.filter(pk=who, role__in=list(STAFF), is_active=True).first()
                if person is None:
                    raise DomainError("Tickets can only be assigned to active support staff.", "bad_assignee")
                t.assigned_to = person
        t.save()
        return Response(self.get_serializer(t).data)

    @action(detail=True, methods=["post"])
    def reply(self, request, pk=None):
        t = self.get_object()
        internal = bool(request.data.get("is_internal")) and request.user.role in STAFF
        body = str(request.data.get("body", "")).strip()
        if not body or len(body) > 5000:
            raise DomainError("Write a message of up to 5000 characters.", "bad_message")
        msg = SupportMessage.objects.create(ticket=t, author=request.user, body=body, is_internal=internal)
        if request.user.role in STAFF and not internal and not t.first_response_at:
            t.first_response_at = timezone.now()
            t.save(update_fields=["first_response_at"])
        if request.user.role not in STAFF and t.status in ("waiting_customer", "waiting_venue"):
            t.status = SupportTicket.Status.OPEN
            t.save(update_fields=["status"])
        if not internal and request.user != t.user:
            notify(t.user, f"Reply to your request: {t.subject}", msg.body[:500])
        return Response(MessageSerializer(msg).data, status=201)
