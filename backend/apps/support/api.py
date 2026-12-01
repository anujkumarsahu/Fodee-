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

    class Meta:
        model = SupportTicket
        fields = ["id", "category", "subject", "restaurant", "status", "assigned_to", "messages", "created_at"]
        read_only_fields = ["status", "assigned_to"]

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

    def get_queryset(self):
        qs = super().get_queryset()
        return qs if self.request.user.role in STAFF else qs.filter(user=self.request.user)

    def perform_create(self, serializer):
        from datetime import timedelta

        from django.utils import timezone

        body = str(self.request.data.get("message") or "").strip()[:5000]
        subject = serializer.validated_data.get("subject", "").strip()
        # double-click / retry guard: the same user cannot open the same request twice within two minutes
        if SupportTicket.objects.filter(user=self.request.user, subject__iexact=subject, created_at__gte=timezone.now() - timedelta(minutes=2)).exists():
            raise DomainError("You just sent this request. We have it and will reply soon.", "duplicate_request")
        t = serializer.save(user=self.request.user)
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
        if not internal and request.user != t.user:
            notify(t.user, f"Reply to your request: {t.subject}", msg.body[:500])
        return Response(MessageSerializer(msg).data, status=201)
