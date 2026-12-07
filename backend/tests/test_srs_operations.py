"""SRS sections 11-13: onboarding workflow and agreement, support priority/SLA, free-marketing requests."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.marketing.models import MarketingRequest
from apps.restaurants.models import Restaurant
from apps.support.models import SupportTicket
from apps.system.models import Role
from tests.conftest import make_user

pytestmark = pytest.mark.django_db


def as_user(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def pending(owner, phoenix):
    return Restaurant.objects.create(owner=owner, name="New Bistro", status="pending", category="cafe")


@pytest.fixture
def marketer(db):
    return make_user("mk@fodee.test", Role.MARKETING_MANAGER)


@pytest.fixture
def support_staff(db):
    return make_user("sup@fodee.test", Role.SUPPORT_STAFF)


# ---------- onboarding workflow ----------
def test_onboarding_walks_through_review_info_agreement_test_and_approval(pending, admin, owner):
    c = as_user(admin)
    url = f"/api/v1/restaurants/{pending.slug}/transition/"
    assert c.post(url, {"to": "under_review"}, format="json").status_code == 200
    assert c.post(url, {"to": "needs_information"}, format="json").status_code == 400  # reason required
    assert c.post(url, {"to": "needs_information", "reason": "Upload licence"}, format="json").status_code == 200
    assert c.post(url, {"to": "approved"}, format="json").status_code == 400  # cannot skip ahead
    assert c.post(url, {"to": "pending"}, format="json").status_code == 200  # owner resubmitted
    for step in ("under_review", "agreement_pending", "ready_for_test"):
        assert c.post(url, {"to": step}, format="json").status_code == 200, step
    assert c.post(f"/api/v1/restaurants/{pending.slug}/approve/").status_code == 200
    h = c.get(f"/api/v1/restaurants/{pending.slug}/history/").json()
    assert [e["to"] for e in h][:2] == ["approved", "ready_for_test"] and h[-1]["to"] == "under_review"
    assert Restaurant.objects.get(pk=pending.pk).status == "approved"


def test_only_platform_admins_can_move_status_and_unknown_status_is_rejected(pending, owner, admin):
    assert as_user(owner).post(f"/api/v1/restaurants/{pending.slug}/transition/", {"to": "approved"}, format="json").status_code in (403, 404)
    assert as_user(admin).post(f"/api/v1/restaurants/{pending.slug}/transition/", {"to": "banana"}, format="json").status_code == 400
    assert as_user(admin).post(f"/api/v1/restaurants/{pending.slug}/transition/", {"to": "closed"}, format="json").status_code == 400


def test_approval_requires_accepted_agreement_when_enabled(pending, admin, owner, settings, default_fee):
    settings.FODEE_REQUIRE_AGREEMENT = True
    assert as_user(admin).post(f"/api/v1/restaurants/{pending.slug}/approve/").status_code == 400
    r = as_user(owner).post(f"/api/v1/restaurants/{pending.slug}/agreement/")
    assert r.status_code == 201 and r.json()["terms"]["percentage"]
    assert as_user(owner).post(f"/api/v1/restaurants/{pending.slug}/agreement/").status_code == 200  # idempotent
    assert as_user(admin).post(f"/api/v1/restaurants/{pending.slug}/approve/").status_code == 200


def test_only_the_owner_can_accept_the_agreement(pending, admin):
    assert as_user(admin).post(f"/api/v1/restaurants/{pending.slug}/agreement/").status_code == 400


def test_status_history_cannot_be_rewritten(pending, admin):
    from django.db.models import ProtectedError
    as_user(admin).post(f"/api/v1/restaurants/{pending.slug}/approve/")
    ev = pending.status_events.first()
    ev.reason = "tampered"
    with pytest.raises(ProtectedError):
        ev.save()


# ---------- support priority and SLA ----------
def make_ticket(user, **kw):
    body = {"category": "other", "subject": kw.pop("subject", "Question"), "message": "Hello", **kw}
    return as_user(user).post("/api/v1/support/tickets/", body, format="json").json()


def test_ticket_gets_number_priority_and_deadlines(customer):
    t = make_ticket(customer, category="payment_dispute", subject="Double charge")
    assert t["number"].startswith("CS-") and t["priority"] == "high"
    assert t["first_response_due_at"] and t["due_at"] and t["sla_breached"] is False
    normal = make_ticket(customer, subject="Hours question")
    assert normal["priority"] == "normal"


def test_first_staff_reply_stops_the_first_response_clock(customer, support_staff):
    t = make_ticket(customer)
    as_user(support_staff).post(f"/api/v1/support/tickets/{t['id']}/reply/", {"body": "Internal", "is_internal": True}, format="json")
    assert SupportTicket.objects.get(pk=t["id"]).first_response_at is None  # internal notes don't count
    as_user(support_staff).post(f"/api/v1/support/tickets/{t['id']}/reply/", {"body": "Hi, looking now"}, format="json")
    assert SupportTicket.objects.get(pk=t["id"]).first_response_at is not None


def test_overdue_ticket_is_flagged(customer):
    t = make_ticket(customer)
    SupportTicket.objects.filter(pk=t["id"]).update(first_response_due_at=timezone.now() - timedelta(hours=1))
    assert as_user(customer).get(f"/api/v1/support/tickets/{t['id']}/").json()["sla_breached"] is True


def test_resolving_needs_a_code_then_customer_can_rate_and_reopen(customer, support_staff):
    t = make_ticket(customer)
    s = as_user(support_staff)
    assert s.patch(f"/api/v1/support/tickets/{t['id']}/", {"status": "resolved"}, format="json").status_code == 400
    r = s.patch(f"/api/v1/support/tickets/{t['id']}/", {"status": "resolved", "resolution_code": "refund_issued", "resolution_notes": "Refunded $5"}, format="json")
    assert r.status_code == 200 and r.json()["resolved_at"]
    assert as_user(customer).post(f"/api/v1/support/tickets/{t['id']}/feedback/", {"score": 9}, format="json").status_code == 400
    assert as_user(customer).post(f"/api/v1/support/tickets/{t['id']}/feedback/", {"score": 5}, format="json").json()["satisfaction"] == 5
    assert as_user(customer).post(f"/api/v1/support/tickets/{t['id']}/reopen/").json()["status"] == "reopened"
    assert as_user(customer).post(f"/api/v1/support/tickets/{t['id']}/reopen/").status_code == 400  # not closed any more


def test_escalate_is_staff_only_and_sets_critical(customer, support_staff):
    t = make_ticket(customer)
    assert as_user(customer).post(f"/api/v1/support/tickets/{t['id']}/escalate/").status_code == 400
    r = as_user(support_staff).post(f"/api/v1/support/tickets/{t['id']}/escalate/").json()
    assert r["status"] == "escalated" and r["priority"] == "critical"


def test_customer_cannot_link_someone_elses_bill(customer, branch, menu, owner):
    from apps.billing.services import create_bill
    bill = create_bill(branch, [{"menu_item_id": menu["burger"].id}], owner)
    other = make_user("other@x.test", Role.CUSTOMER)
    r = as_user(other).post("/api/v1/support/tickets/", {"category": "incorrect_bill", "subject": "Wrong bill", "message": "x", "related_bill": bill.id}, format="json")
    assert r.status_code == 400


# ---------- free marketing requests ----------
def req(owner, restaurant, service="photography", **kw):
    return as_user(owner).post("/api/v1/marketing/requests/", {"restaurant": restaurant.id, "service": service, "objective": "More weekday lunch covers", **kw}, format="json")


def move(user, rid, to, **kw):
    return as_user(user).post(f"/api/v1/marketing/requests/{rid}/transition/", {"to": to, **kw}, format="json")


def test_full_marketing_lifecycle_with_release_venue_approval_and_evidence(owner, restaurant, marketer):
    r = req(owner, restaurant)
    assert r.status_code == 201 and r.json()["status"] == "requested"
    rid = r.json()["id"]
    assert move(marketer, rid, "accepted").status_code == 400  # eligibility review comes first
    assert move(marketer, rid, "eligibility_review").status_code == 200
    assert move(marketer, rid, "accepted").status_code == 200
    assert move(marketer, rid, "brief_confirmed").status_code == 200
    assert move(marketer, rid, "scheduled").status_code == 400  # needs a date
    assert move(marketer, rid, "scheduled", scheduled_for=(timezone.now() + timedelta(days=3)).isoformat()).status_code == 200
    assert move(marketer, rid, "in_production").status_code == 400  # photography needs a signed release
    assert as_user(owner).post(f"/api/v1/marketing/requests/{rid}/release/").status_code == 200
    assert move(marketer, rid, "in_production").status_code == 200
    assert move(marketer, rid, "venue_review").status_code == 200
    assert as_user(marketer).post(f"/api/v1/marketing/requests/{rid}/approve/").status_code == 400  # only the venue approves
    assert as_user(owner).post(f"/api/v1/marketing/requests/{rid}/approve/").status_code == 200
    assert move(marketer, rid, "published").status_code == 400
    assert move(marketer, rid, "published", publication_url="https://instagram.com/p/abc").status_code == 200
    assert move(marketer, rid, "completed").status_code == 400  # evidence first
    assert move(marketer, rid, "evidence_attached", evidence_url="https://example.com/proof.png").status_code == 200
    done = move(marketer, rid, "completed").json()
    assert done["status"] == "completed" and done["completed_at"] and len(done["events"]) >= 10
    assert move(marketer, rid, "scheduled", scheduled_for="2030-01-01T10:00:00Z").status_code == 400  # finished


def test_changes_can_be_requested_and_decline_needs_a_reason(owner, restaurant, marketer):
    rid = req(owner, restaurant, service="listing").json()["id"]
    move(marketer, rid, "eligibility_review")
    assert move(marketer, rid, "declined").status_code == 400
    assert move(marketer, rid, "declined", note="Outside service area").json()["status_reason"] == "Outside service area"


def test_limits_duplicates_and_eligibility(owner, restaurant, marketer, customer, settings, phoenix):
    settings.FODEE_MARKETING_MONTHLY_LIMIT = 2
    assert req(owner, restaurant, "photography").status_code == 201
    assert req(owner, restaurant, "photography").status_code == 400  # same service already open
    assert req(owner, restaurant, "video").status_code == 201
    assert req(owner, restaurant, "flyer").status_code == 400  # monthly limit
    waiting = Restaurant.objects.create(owner=make_user("o2@x.test", Role.RESTAURANT_OWNER), name="Not Yet", status="pending", category="cafe")
    assert req(waiting.owner, waiting).status_code == 400  # not approved yet
    assert as_user(customer).post("/api/v1/marketing/requests/", {"restaurant": restaurant.id, "service": "social", "objective": "x"}, format="json").status_code in (400, 403)


def test_restaurants_only_see_their_own_requests_and_cannot_force_status(owner, restaurant, marketer):
    rid = req(owner, restaurant).json()["id"]
    rival = make_user("rival@x.test", Role.RESTAURANT_OWNER)
    assert as_user(rival).get(f"/api/v1/marketing/requests/{rid}/").status_code == 404
    assert as_user(owner).post(f"/api/v1/marketing/requests/{rid}/transition/", {"to": "completed"}, format="json").status_code == 400
    assert as_user(owner).patch(f"/api/v1/marketing/requests/{rid}/", {"status": "completed"}, format="json").status_code == 405
    assert len(as_user(marketer).get("/api/v1/marketing/requests/").json()["results"]) == 1
    assert MarketingRequest.objects.get(pk=rid).status == "requested"
