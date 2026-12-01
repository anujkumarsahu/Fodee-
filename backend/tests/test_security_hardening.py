"""Duplicate-entry prevention, brute-force protection, history protection and mass-assignment checks."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.billing.models import Bill
from apps.menus.models import MenuCategory, MenuItem
from apps.settlements.models import ServiceChargeRule
from apps.system.models import AuditLog, Role, User
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
REG = {"full_name": "Dup Test", "email": "dup@example.com", "password": "Strong-Pass-123", "confirm_password": "Strong-Pass-123", "accept_terms": True}


def api(user=None):
    c = APIClient()
    if user: c.force_authenticate(user)
    return c


# ---------- login lock-out ----------
def test_five_wrong_passwords_lock_the_account_then_it_recovers(customer):
    customer.set_password("Right-Pass-123"); customer.save()
    c = APIClient()
    for _ in range(5):
        assert c.post("/api/v1/auth/token/", {"email": customer.email, "password": "nope"}, format="json").status_code == 401
    r = c.post("/api/v1/auth/token/", {"email": customer.email, "password": "Right-Pass-123"}, format="json")
    assert r.status_code == 429 and r.json()["error"]["code"] == "locked"
    assert AuditLog.objects.filter(action="auth.account_locked").exists()
    User.objects.filter(pk=customer.pk).update(locked_until=timezone.now() - timedelta(seconds=1))
    assert c.post("/api/v1/auth/token/", {"email": customer.email, "password": "Right-Pass-123"}, format="json").status_code == 200
    customer.refresh_from_db(); assert customer.failed_login_count == 0 and customer.locked_until is None


def test_unknown_email_gets_the_same_failure_as_a_wrong_password(customer):
    r = APIClient().post("/api/v1/auth/token/", {"email": "ghost@example.com", "password": "x"}, format="json")
    assert r.status_code == 401


# ---------- duplicate people ----------
def test_email_is_unique_ignoring_case_in_api_and_database():
    c = APIClient()
    assert c.post("/api/v1/auth/register/", REG, format="json").status_code == 201
    assert c.post("/api/v1/auth/register/", {**REG, "email": "DUP@Example.com"}, format="json").status_code == 400
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="Dup@EXAMPLE.com", full_name="x")


def test_admin_cannot_create_a_case_variant_of_an_existing_email(customer):
    admin = make_user("boss@fodee.test", role=Role.SUPER_ADMIN)
    r = api(admin).post("/api/v1/admin/users/", {"email": customer.email.upper(), "full_name": "Twin", "role": "customer", "password": "Strong-Pass-123"}, format="json")
    assert r.status_code == 400


def test_registration_cannot_choose_a_role(db):
    c = APIClient()
    assert c.post("/api/v1/auth/register/", {**REG, "role": "super_admin", "is_staff": True, "is_superuser": True}, format="json").status_code == 201
    u = User.objects.get(email="dup@example.com")
    assert u.role == Role.CUSTOMER and not u.is_staff and not u.is_superuser


def test_profile_update_cannot_change_role_or_email(customer):
    api(customer).patch("/api/v1/auth/me/", {"role": "super_admin", "email": "new@x.com", "is_active": False, "full_name": "New Name"}, format="json")
    customer.refresh_from_db()
    assert customer.role == Role.CUSTOMER and customer.email == "cust@fodee.test" and customer.is_active and customer.full_name == "New Name"


# ---------- duplicate menu / discounts / restaurants ----------
def test_menu_category_item_and_discount_names_cannot_repeat(owner, branch):
    c = api(owner)
    assert c.post("/api/v1/menu/categories/", {"branch": branch.id, "name": "Mains"}, format="json").status_code == 201
    r = c.post("/api/v1/menu/categories/", {"branch": branch.id, "name": "  mains "}, format="json")
    assert r.status_code == 400 and "already exists" in str(r.json())
    cat = MenuCategory.objects.get(name="Mains")
    assert c.post("/api/v1/menu/items/", {"category": cat.id, "name": "Taco", "price": "5.00"}, format="json").status_code == 201
    assert c.post("/api/v1/menu/items/", {"category": cat.id, "name": "TACO", "price": "6.00"}, format="json").status_code == 400
    with pytest.raises(IntegrityError), transaction.atomic():
        MenuItem.objects.create(category=cat, name="taco", price=Decimal("1"))
    body = {"branch": branch.id, "name": "Lunch 10%", "kind": "weekday", "value_type": "percent", "value": "10", "days_of_week": [0, 1, 2, 3, 4]}
    assert c.post("/api/v1/discounts/rules/", body, format="json").status_code == 201
    assert c.post("/api/v1/discounts/rules/", {**body, "name": "lunch 10%"}, format="json").status_code == 400


def test_restaurant_name_cannot_repeat_but_a_second_branch_is_fine(admin, phoenix):
    c = api(admin)
    body = {"name": "Taco Town", "category": "restaurant", "city": phoenix.slug, "address_line1": "1 Main St", "owner_email": "taco@example.com"}
    first = c.post("/api/v1/restaurants/", body, format="json")
    assert first.status_code == 201, first.content
    assert c.post("/api/v1/restaurants/", {**body, "name": "taco  town", "owner_email": "t2@example.com"}, format="json").status_code == 400


# ---------- fee rules ----------
def test_new_active_fee_rule_replaces_the_old_one_and_only_one_can_be_active(db):
    fin = make_user("fin@fodee.test", role=Role.FINANCE_MANAGER)
    c = api(fin)
    c.post("/api/v1/settlements/service-charge-rules/", {"percentage": "10", "basis": "discounted_subtotal", "currency": "USD"}, format="json")
    r = c.post("/api/v1/settlements/service-charge-rules/", {"percentage": "12", "basis": "discounted_subtotal", "currency": "USD"}, format="json")
    assert r.status_code == 201
    active = ServiceChargeRule.objects.filter(restaurant=None, currency="USD", is_active=True)
    assert active.count() == 1 and active.first().percentage == Decimal("12")
    assert AuditLog.objects.filter(action="service_charge.created").count() == 2
    with pytest.raises(IntegrityError), transaction.atomic():
        ServiceChargeRule.objects.create(percentage=Decimal("5"), currency="USD", is_active=True)


# ---------- students ----------
def test_one_pending_verification_and_no_reuse_of_a_university_email(customer, student):
    body = {"method": "university_email", "institution": "ASU", "university_email": "kid@asu.edu"}
    assert api(customer).post("/api/v1/students/verifications/", body, format="json").status_code == 201
    assert api(customer).post("/api/v1/students/verifications/", {**body, "university_email": "other@asu.edu"}, format="json").status_code == 400
    r = api(student).post("/api/v1/students/verifications/", {**body, "university_email": "KID@asu.edu"}, format="json")
    assert r.status_code == 400 and "already used" in str(r.json())


# ---------- double submit ----------
def test_double_click_on_create_bill_returns_the_same_bill(owner, branch, menu):
    c = api(owner)
    body = {"branch": branch.id, "items": [{"menu_item_id": menu["burger"].id, "quantity": 2}]}
    a = c.post("/api/v1/billing/bills/", body, format="json"); b = c.post("/api/v1/billing/bills/", body, format="json")
    assert a.status_code == 201 and b.status_code == 200 and a.json()["bill_number"] == b.json()["bill_number"]
    assert Bill.objects.count() == 1
    other = c.post("/api/v1/billing/bills/", {"branch": branch.id, "items": [{"menu_item_id": menu["burger"].id, "quantity": 3}]}, format="json")
    assert other.status_code == 201 and Bill.objects.count() == 2


def test_absurd_quantities_are_rejected(owner, branch, menu):
    r = api(owner).post("/api/v1/billing/bills/", {"branch": branch.id, "items": [{"menu_item_id": menu["burger"].id, "quantity": 100000}]}, format="json")
    assert r.status_code == 400 and Bill.objects.count() == 0


def test_the_same_support_request_twice_in_two_minutes_is_refused(customer):
    body = {"category": "refund", "subject": "Charged twice", "message": "Help"}
    assert api(customer).post("/api/v1/support/tickets/", body, format="json").status_code == 201
    assert api(customer).post("/api/v1/support/tickets/", body, format="json").status_code == 400


def test_ticket_status_and_assignee_are_validated(customer):
    staff = make_user("sup@fodee.test", role=Role.SUPPORT_STAFF)
    t = api(customer).post("/api/v1/support/tickets/", {"category": "other", "subject": "Hi", "message": "x"}, format="json").json()["id"]
    c = api(staff)
    assert c.patch(f"/api/v1/support/tickets/{t}/", {"status": "banana"}, format="json").status_code == 400
    assert c.patch(f"/api/v1/support/tickets/{t}/", {"assigned_to": customer.id}, format="json").status_code == 400
    assert c.patch(f"/api/v1/support/tickets/{t}/", {"assigned_to": staff.id, "status": "in_progress"}, format="json").status_code == 200
    assert c.post(f"/api/v1/support/tickets/{t}/reply/", {"body": "   "}, format="json").status_code == 400


# ---------- history cannot be lost ----------
def test_audit_log_cannot_be_edited_or_deleted(admin):
    entry = AuditLog.record(admin, "x.test", admin)
    from django.db.models import ProtectedError
    with pytest.raises(ProtectedError):
        entry.action = "tampered"; entry.save()
    with pytest.raises(ProtectedError), transaction.atomic():
        entry.delete()
    with pytest.raises(ProtectedError), transaction.atomic():
        AuditLog.objects.all().delete()


def test_deleting_something_used_by_history_is_a_clean_409(admin, branch, customer):
    from apps.discounts.models import DiscountRule, DiscountUsage
    rule = DiscountRule.objects.create(branch=branch, name="Used", kind="weekday", value_type="percent", value=Decimal("10"), days_of_week=[0])
    bill = Bill.objects.create(branch=branch, currency="USD")
    DiscountUsage.objects.create(rule=rule, customer=customer, bill=bill, amount=Decimal("1"))
    r = api(admin).delete(f"/api/v1/discounts/rules/{rule.id}/")
    assert r.status_code == 409 and r.json()["error"]["code"] == "in_use"


# ---------- response headers ----------
def test_api_responses_are_not_cacheable_and_carry_security_headers(customer):
    r = api(customer).get("/api/v1/auth/me/")
    assert r["Cache-Control"] == "no-store" and "frame-ancestors 'none'" in r["Content-Security-Policy"] and r["X-Content-Type-Options"] == "nosniff"
    assert "geolocation=()" in r["Permissions-Policy"]
