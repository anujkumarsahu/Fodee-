import io
import json
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from apps.payments.gateways import MockGateway
from apps.restaurants.models import Restaurant
from apps.system.models import AuditLog, Role
from tests.conftest import PASSWORD, make_user

pytestmark = pytest.mark.django_db
V = "/api/v1"


def png(name="dish.png", size=(10, 10)):
    buf = io.BytesIO()
    Image.new("RGB", size, "orange").save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


# ---------------------------------------------------------------- auth & registration

def test_customer_registration_and_login(api, phoenix):
    payload = {
        "email": "New@Example.com", "full_name": "New Person", "mobile": "+1 602 555 0100", "password": PASSWORD,
        "confirm_password": PASSWORD, "city": "phoenix", "accept_terms": True,
    }
    r = api.post(f"{V}/auth/register/", payload, format="json")
    assert r.status_code == 201 and r.data["role"] == "customer" and r.data["email"] == "new@example.com"
    assert api.post(f"{V}/auth/register/", payload, format="json").status_code == 400  # duplicate account
    t = api.post(f"{V}/auth/token/", {"email": "new@example.com", "password": PASSWORD}, format="json")
    assert t.status_code == 200 and "access" in t.data and "refresh" not in t.data and "fodee_refresh" in t.cookies


@pytest.mark.parametrize("patch,field", [
    ({"confirm_password": "nope"}, "confirm_password"),
    ({"accept_terms": False}, "accept_terms"),
    ({"password": "123", "confirm_password": "123"}, "non_field_errors"),
    ({"city": "atlantis"}, "city"),
])
def test_registration_validation(api, phoenix, patch, field):
    payload = {"email": "a@b.com", "full_name": "A", "password": PASSWORD, "confirm_password": PASSWORD, "accept_terms": True, **patch}
    r = api.post(f"{V}/auth/register/", payload, format="json")
    assert r.status_code == 400


def test_register_cannot_choose_a_role(api, phoenix):
    payload = {"email": "sneaky@b.com", "full_name": "S", "password": PASSWORD, "confirm_password": PASSWORD,
               "accept_terms": True, "role": "super_admin"}
    r = api.post(f"{V}/auth/register/", payload, format="json")
    assert r.status_code == 201 and r.data["role"] == "customer"


def test_native_client_refresh_rotation_and_logout_blacklist(api, customer):
    h = {"HTTP_X_FODEE_CLIENT": "native"}
    t = api.post(f"{V}/auth/token/", {"email": customer.email, "password": PASSWORD}, format="json", **h).data
    new = api.post(f"{V}/auth/token/refresh/", {"refresh": t["refresh"]}, format="json", **h)
    assert new.status_code == 200
    assert api.post(f"{V}/auth/token/refresh/", {"refresh": t["refresh"]}, format="json", **h).status_code == 401  # rotated away
    assert api.post(f"{V}/auth/logout/", {"refresh": new.data["refresh"]}, format="json", **h).status_code == 200
    assert api.post(f"{V}/auth/token/refresh/", {"refresh": new.data["refresh"]}, format="json", **h).status_code == 401


def test_web_login_sets_httponly_cookie_and_hides_refresh_token(api, customer):
    r = api.post(f"{V}/auth/token/", {"email": customer.email, "password": PASSWORD}, format="json")
    assert r.status_code == 200 and "refresh" not in r.data and r.data["access"]
    c = r.cookies["fodee_refresh"]
    assert c["httponly"] and c["samesite"] == "Lax" and c["path"] == "/api/v1/auth/"


def test_cookie_refresh_requires_web_header_and_rotates(api, customer):
    api.post(f"{V}/auth/token/", {"email": customer.email, "password": PASSWORD}, format="json")
    assert api.post(f"{V}/auth/token/refresh/", {}, format="json").status_code == 401  # no CSRF header
    ok = api.post(f"{V}/auth/token/refresh/", {}, format="json", HTTP_X_FODEE_CLIENT="web")
    assert ok.status_code == 200 and ok.data["access"] and "refresh" not in ok.data
    assert "fodee_refresh" in ok.cookies  # rotated cookie


def test_logout_clears_cookie_and_blocks_reuse(api, customer):
    api.post(f"{V}/auth/token/", {"email": customer.email, "password": PASSWORD}, format="json")
    old = api.cookies["fodee_refresh"].value
    out = api.post(f"{V}/auth/logout/", {}, format="json", HTTP_X_FODEE_CLIENT="web")
    assert out.status_code == 200 and out.cookies["fodee_refresh"].value == ""
    api.cookies["fodee_refresh"] = old
    assert api.post(f"{V}/auth/token/refresh/", {}, format="json", HTTP_X_FODEE_CLIENT="web").status_code == 401


def test_endpoints_require_authentication(api):
    for url in ("/auth/me/", "/billing/bills/", "/payments/", "/admin/dashboard/", "/settlements/details/"):
        assert api.get(f"{V}{url}").status_code == 401


# ---------------------------------------------------------------- roles & scoping

def test_only_super_admin_can_create_admins(auth, admin, super_admin):
    body = {"email": "new-admin@fodee.test", "full_name": "N", "role": "admin", "password": PASSWORD}
    assert auth(admin).post(f"{V}/admin/users/", body, format="json").status_code == 400
    r = auth(super_admin).post(f"{V}/admin/users/", body, format="json")
    assert r.status_code == 201
    assert AuditLog.objects.filter(action="user.created").exists()


def test_customers_and_restaurants_cannot_use_admin_apis(auth, customer, owner):
    for user in (customer, owner):
        c = auth(user)
        assert c.get(f"{V}/admin/users/").status_code == 403
        assert c.get(f"{V}/admin/dashboard/").status_code == 403
        assert c.get(f"{V}/admin/audit-logs/").status_code == 403
        assert c.post(f"{V}/settlements/service-charge-rules/", {"percentage": "1"}, format="json").status_code == 403


def test_admin_onboards_a_restaurant_end_to_end(auth, admin, phoenix):
    c = auth(admin)
    r = c.post(f"{V}/restaurants/", {"name": "Taco Town", "category": "fast_food", "owner_email": "taco@owner.test"}, format="json")
    assert r.status_code == 201 and r.data["status"] == "approved"
    owner = r.data["owner"]
    b = c.post(f"{V}/restaurants/branches/", {"restaurant": r.data["id"], "city": phoenix.id, "name": "Main", "address": "5 Cactus Rd"}, format="json")
    assert b.status_code == 201 and b.data["currency"] == "USD"
    cat = c.post(f"{V}/menu/categories/", {"branch": b.data["id"], "name": "Tacos"}, format="json")
    item = c.post(f"{V}/menu/items/", {"category": cat.data["id"], "name": "Al Pastor", "price": "4.50"}, format="json")
    assert item.status_code == 201
    rule = c.post(f"{V}/discounts/rules/", {"branch": b.data["id"], "name": "Taco Tuesday", "kind": "weekday", "value": "15", "days_of_week": [1]}, format="json")
    assert rule.status_code == 201
    # visible to the public
    pub = c.__class__().get(f"{V}/restaurants/?branches__city__slug=phoenix")
    assert pub.status_code == 200 and [x["name"] for x in pub.data["results"]] == ["Taco Town"]
    assert owner is not None


def test_self_registration_is_off_by_default(auth, customer):
    r = auth(customer).post(f"{V}/restaurants/", {"name": "DIY Diner"}, format="json")
    assert r.status_code == 400 and r.data["error"]["code"] == "self_registration_disabled"


@override_settings(FODEE_ALLOW_RESTAURANT_SELF_REGISTRATION=True)
def test_self_registered_restaurant_is_hidden_until_approved(auth, api, customer, admin, phoenix):
    r = auth(customer).post(f"{V}/restaurants/", {"name": "DIY Diner"}, format="json")
    assert r.status_code == 201 and r.data["status"] == "pending"
    assert api.get(f"{V}/restaurants/").data["results"] == []
    customer.refresh_from_db()
    assert customer.role == Role.RESTAURANT_OWNER
    assert auth(admin).post(f"{V}/restaurants/{r.data['slug']}/approve/").status_code == 200
    # still hidden: no active branch yet
    assert api.get(f"{V}/restaurants/").data["results"] == []


def test_restaurant_approval_workflow_and_audit(auth, admin, owner):
    r = Restaurant.objects.create(owner=owner, name="Pending Place")
    c = auth(admin)
    assert c.post(f"{V}/restaurants/{r.slug}/reject/", {}, format="json").status_code == 400  # reason required
    assert c.post(f"{V}/restaurants/{r.slug}/reject/", {"reason": "No licence"}, format="json").data["status"] == "rejected"
    assert c.post(f"{V}/restaurants/{r.slug}/suspend/").status_code == 400  # only approved can be suspended
    assert c.post(f"{V}/restaurants/{r.slug}/approve/").data["status"] == "approved"
    assert c.post(f"{V}/restaurants/{r.slug}/suspend/", {"reason": "complaints"}, format="json").data["status"] == "suspended"
    assert c.post(f"{V}/restaurants/{r.slug}/reactivate/").data["status"] == "approved"
    # only successful transitions are audited: reject, approve, suspend, reactivate
    assert list(AuditLog.objects.filter(entity_type="Restaurant").order_by("id").values_list("action", flat=True)) == [
        "restaurant.rejected", "restaurant.approved", "restaurant.suspended", "restaurant.approved",
    ]
    assert auth(owner).post(f"{V}/restaurants/{r.slug}/approve/").status_code == 403


def test_deleting_a_restaurant_is_soft(auth, admin, restaurant):
    assert auth(admin).delete(f"{V}/restaurants/{restaurant.slug}/").status_code == 204
    restaurant.refresh_from_db()
    assert restaurant.is_deleted


def test_owner_cannot_touch_another_restaurants_data(auth, owner, branch, menu, phoenix, make_rule):
    other_owner = make_user("owner2@other.test", Role.RESTAURANT_OWNER)
    other = Restaurant.objects.create(owner=other_owner, name="Other Eats", status="approved")
    c = auth(other_owner)
    # cannot edit, create under, or even see (in the private scope) a foreign restaurant's records
    assert c.patch(f"{V}/menu/items/{menu['burger'].id}/", {"price": "1.00"}, format="json").status_code == 404
    assert c.post(f"{V}/menu/categories/", {"branch": branch.id, "name": "Hack"}, format="json").status_code == 400
    rule = make_rule(branch)
    assert c.patch(f"{V}/discounts/rules/{rule.id}/", {"value": "99"}, format="json").status_code == 404
    assert c.post(f"{V}/discounts/rules/", {"branch": branch.id, "name": "x", "value": "5"}, format="json").status_code == 400
    assert c.patch(f"{V}/restaurants/{owner.owned_restaurants.first().slug}/", {"name": "Hijacked"}, format="json").status_code == 404
    assert c.post(f"{V}/billing/bills/", {"branch": branch.id, "items": [{"name": "x", "unit_price": "1"}]}, format="json").status_code == 400
    assert c.get(f"{V}/restaurants/branches/?scope=private").data["results"] == []
    assert other.owner_id == other_owner.id


def test_staff_can_work_but_not_edit_the_profile(auth, owner, restaurant, branch, menu):
    staff = make_user("staff@joe.test", Role.RESTAURANT_STAFF)
    r = auth(owner).post(f"{V}/restaurants/staff/", {"restaurant": restaurant.id, "email": staff.email}, format="json")
    assert r.status_code == 201
    c = auth(staff)
    assert c.patch(f"{V}/menu/items/{menu['burger'].id}/", {"is_available": False}, format="json").status_code == 200
    assert c.patch(f"{V}/restaurants/{restaurant.slug}/", {"name": "Renamed"}, format="json").status_code == 403


def test_public_menu_hides_unavailable_restaurants(api, restaurant, branch, menu):
    assert len(api.get(f"{V}/menu/items/").data["results"]) == 2
    restaurant.status = "suspended"
    restaurant.save()
    assert api.get(f"{V}/menu/items/").data["results"] == []
    assert api.get(f"{V}/restaurants/").data["results"] == []


def test_menu_price_history_and_image_validation(auth, owner, branch, menu):
    c = auth(owner)
    iid = menu["burger"].id
    assert c.patch(f"{V}/menu/items/{iid}/", {"price": "65.00"}, format="json").status_code == 200
    menu["burger"].refresh_from_db()
    assert [(h.old_price, h.new_price) for h in menu["burger"].price_history.all()] == [(Decimal("60.00"), Decimal("65.00"))]
    ok = c.patch(f"{V}/menu/items/{iid}/", {"image": png()}, format="multipart")
    assert ok.status_code == 200 and ok.data["image"]
    bad = c.patch(f"{V}/menu/items/{iid}/", {"image": SimpleUploadedFile("x.gif", b"GIF89a", content_type="image/gif")}, format="multipart")
    assert bad.status_code == 400


@pytest.mark.parametrize("body", [
    {"value": "120", "value_type": "percent"},
    {"value": "10", "start_time": "17:00:00"},
    {"value": "10", "start_date": "2026-12-01", "end_date": "2026-11-01"},
    {"value": "10", "days_of_week": [7]},
    {"value": "0"},
])
def test_discount_rule_validation(auth, owner, branch, body):
    r = auth(owner).post(f"{V}/discounts/rules/", {"branch": branch.id, "name": "Bad", **body}, format="json")
    assert r.status_code == 400


def test_student_rule_forces_student_only_and_offers_page(auth, api, owner, branch, make_rule):
    r = auth(owner).post(f"{V}/discounts/rules/", {"branch": branch.id, "name": "Study", "kind": "student", "value": "5"}, format="json")
    assert r.status_code == 201
    from apps.discounts.models import DiscountRule

    assert DiscountRule.objects.get(pk=r.data["id"]).student_only is True
    offers = api.get(f"{V}/discounts/offers/?city=phoenix&kind=student")
    assert offers.status_code == 200 and offers.data[0]["restaurant"]["name"] == "Joe's Grill"


def test_admin_can_suspend_an_offer(auth, api, admin, owner, branch, make_rule):
    rule = make_rule(branch)
    assert auth(owner).post(f"{V}/discounts/rules/{rule.id}/suspend/").status_code == 403
    assert auth(admin).post(f"{V}/discounts/rules/{rule.id}/suspend/").status_code == 200
    assert api.get(f"{V}/discounts/offers/").data == []


# ---------------------------------------------------------------- students

def test_student_verification_flow(auth, customer, admin, branch, make_rule):
    c = auth(customer)
    assert c.post(f"{V}/students/verifications/", {"method": "university_email"}, format="json").status_code == 400
    r = c.post(f"{V}/students/verifications/", {"method": "university_email", "university_email": "me@asu.edu", "institution": "ASU"}, format="json")
    assert r.status_code == 201 and r.data["status"] == "pending"
    assert r.data["user_email"] == customer.email and r.data["user_full_name"] == customer.full_name
    assert c.post(f"{V}/students/verifications/", {"method": "student_id", "student_id_reference": "1"}, format="json").status_code == 400  # one pending at a time
    assert c.get(f"{V}/students/verifications/status/").data == {"verified": False}
    assert c.post(f"{V}/students/verifications/{r.data['id']}/approve/").status_code == 403
    a = auth(admin)
    assert a.post(f"{V}/students/verifications/{r.data['id']}/reject/", {}, format="json").status_code == 400
    assert a.post(f"{V}/students/verifications/{r.data['id']}/approve/").data["status"] == "approved"
    assert c.get(f"{V}/students/verifications/status/").data == {"verified": True}
    assert a.post(f"{V}/students/verifications/{r.data['id']}/approve/").status_code == 400  # not pending any more


def test_customers_only_see_their_own_verifications(auth, customer, student):
    assert auth(customer).get(f"{V}/students/verifications/").data["results"] == []
    assert len(auth(student).get(f"{V}/students/verifications/").data["results"]) == 1


# ---------------------------------------------------------------- the full customer journey

def sign(body: dict):
    raw = json.dumps(body).encode()
    return raw, MockGateway.sign(raw)


def test_full_dine_in_journey_over_http(auth, api, owner, admin, student, branch, menu, make_rule, default_fee):
    make_rule(branch, name="Happy", kind="happy_hour", value=Decimal("20"), priority=1)
    make_rule(branch, name="Student", kind="student", value=Decimal("5"), student_only=True, priority=2)
    restaurant_c, student_c = auth(owner), auth(student)

    table = restaurant_c.post(f"{V}/dining/tables/", {"branch": branch.id, "label": "T1"}, format="json").data
    qr = restaurant_c.post(f"{V}/dining/qr-codes/", {"branch": branch.id, "table": table["id"]}, format="json").data
    bill = restaurant_c.post(f"{V}/billing/bills/", {
        "branch": branch.id, "table": table["id"],
        "items": [{"menu_item_id": menu["burger"].id, "quantity": 1}, {"menu_item_id": menu["fries"].id, "quantity": 2}],
    }, format="json")
    assert bill.status_code == 201 and bill.data["subtotal"] == "100.00"

    scan = student_c.post(f"{V}/dining/scan/", {"token": qr["token"]}, format="json")
    assert scan.status_code == 200 and scan.data["table"] == "T1" and scan.data["open_bills"][0]["bill_number"] == bill.data["bill_number"]

    found = student_c.get(f"{V}/billing/bills/lookup/?number={bill.data['bill_number'].lower()}")
    assert found.status_code == 200
    priced = student_c.post(f"{V}/billing/bills/{bill.data['id']}/price/")
    assert priced.status_code == 200
    # $100 -> happy hour 20% -> $80 -> student 5% -> $76 -> +10% tax -> $83.60
    assert (priced.data["discount_total"], priced.data["discounted_subtotal"], priced.data["total_payable"]) == ("24.00", "76.00", "83.60")
    assert [d["rule_name"] for d in priced.data["discounts"]] == ["Happy", "Student"]

    # QR/scan alone never pays: needs an idempotency key and a signed webhook
    assert student_c.post(f"{V}/payments/checkout/", {"bill": bill.data["id"]}, format="json").status_code == 400
    pay = student_c.post(f"{V}/payments/checkout/", {"bill": bill.data["id"]}, format="json", HTTP_IDEMPOTENCY_KEY="abc-123")
    assert pay.status_code == 201 and pay.data["status"] == "pending"
    again = student_c.post(f"{V}/payments/checkout/", {"bill": bill.data["id"]}, format="json", HTTP_IDEMPOTENCY_KEY="abc-123")
    assert again.data["id"] == pay.data["id"]
    assert student_c.get(f"{V}/billing/bills/{bill.data['id']}/").data["status"] == "priced"

    event = {"event_id": "evt_http_1", "type": "payment.succeeded", "provider_reference": pay.data["provider_reference"],
             "amount": "83.60", "currency": "USD"}
    raw, sig = sign(event)
    assert api.post(f"{V}/payments/webhooks/mock/", raw, content_type="application/json", HTTP_X_FODEE_SIGNATURE="bad").status_code == 400
    ok = api.post(f"{V}/payments/webhooks/mock/", raw, content_type="application/json", HTTP_X_FODEE_SIGNATURE=sig)
    assert ok.status_code == 200 and ok.data["status"] == "succeeded"
    assert api.post(f"{V}/payments/webhooks/mock/", raw, content_type="application/json", HTTP_X_FODEE_SIGNATURE=sig).data["status"] == "duplicate"

    history = student_c.get(f"{V}/payments/").data["results"]
    assert len(history) == 1 and history[0]["status"] == "successful" and history[0]["discount_total"] == "24.00"
    assert student_c.get(f"{V}/billing/bills/{bill.data['id']}/").data["status"] == "paid"

    # restaurant sees its settlement lines; fee = 10% of the $76 discounted subtotal
    lines = restaurant_c.get(f"{V}/settlements/details/").data["results"]
    assert len(lines) == 1 and lines[0]["fodee_fee"] == "7.60" and lines[0]["restaurant_payable"] == "76.00"
    assert restaurant_c.get(f"{V}/settlements/summary/").data["payable"] == "76.00"
    assert student_c.get(f"{V}/settlements/details/").data["results"] == []   # customers see no settlements

    # finance/admin refunds; customers cannot
    assert student_c.post(f"{V}/payments/{pay.data['id']}/refund/", {"amount": "10"}, format="json").status_code == 403
    finance_c = auth(admin)
    assert finance_c.post(f"{V}/payments/{pay.data['id']}/refund/", {"amount": "10", "reason": "cold food"}, format="json").status_code == 400
    refund = finance_c.post(
        f"{V}/payments/{pay.data['id']}/refund/", {"amount": "10", "reason": "cold food"},
        format="json", HTTP_IDEMPOTENCY_KEY="refund-http-1",
    )
    replay = finance_c.post(
        f"{V}/payments/{pay.data['id']}/refund/", {"amount": "10", "reason": "cold food"},
        format="json", HTTP_IDEMPOTENCY_KEY="refund-http-1",
    )
    assert refund.status_code == 201 and replay.data["id"] == refund.data["id"]

    dash = auth(admin).get(f"{V}/admin/dashboard/").data
    assert dash["dining_transactions"] == 1 and dash["payment_volume"] == "83.60" and dash["total_discounts"] == "24.00"

    # review only by a paying customer, once
    review = student_c.post(f"{V}/reviews/", {"bill": bill.data["id"], "rating": 5, "comment": "Great"}, format="json")
    assert review.status_code == 201
    assert student_c.post(f"{V}/reviews/", {"bill": bill.data["id"], "rating": 4}, format="json").status_code == 400


def test_customer_cannot_see_or_pay_someone_elses_bill(auth, owner, student, customer, branch, menu, default_fee):
    bill = auth(owner).post(f"{V}/billing/bills/", {"branch": branch.id, "items": [{"menu_item_id": menu["fries"].id}]}, format="json").data
    assert auth(student).post(f"{V}/billing/bills/{bill['id']}/price/").status_code == 200
    other = auth(customer)
    assert other.get(f"{V}/billing/bills/{bill['id']}/").status_code == 404
    assert other.post(f"{V}/billing/bills/{bill['id']}/price/").status_code == 404
    assert other.get(f"{V}/billing/bills/lookup/?number={bill['bill_number']}").status_code == 404
    assert other.post(f"{V}/payments/checkout/", {"bill": bill["id"]}, format="json", HTTP_IDEMPOTENCY_KEY="z").status_code == 404


def test_customer_cannot_create_bills_or_scan_invalid_qr(auth, customer, branch, menu):
    c = auth(customer)
    assert c.post(f"{V}/billing/bills/", {"branch": branch.id, "items": [{"name": "x", "unit_price": "1"}]}, format="json").status_code == 400
    assert c.post(f"{V}/dining/scan/", {"token": "nonsense"}, format="json").status_code == 404


def test_simulator_is_available_only_in_debug_for_own_mock_payment(auth, student, owner, branch, menu, default_fee):
    bill = auth(owner).post(f"{V}/billing/bills/", {"branch": branch.id, "items": [{"menu_item_id": menu["fries"].id}]}, format="json").data
    c = auth(student)
    c.post(f"{V}/billing/bills/{bill['id']}/price/")
    pay = c.post(f"{V}/payments/checkout/", {"bill": bill["id"]}, format="json", HTTP_IDEMPOTENCY_KEY="sim").data
    with override_settings(DEBUG=False, FODEE_ENABLE_MOCK_SIMULATOR=True):
        assert c.post(f"{V}/payments/{pay['id']}/simulate/", {}, format="json").status_code == 404
    with override_settings(DEBUG=True, FODEE_ENABLE_MOCK_SIMULATOR=False):
        assert c.post(f"{V}/payments/{pay['id']}/simulate/", {}, format="json").status_code == 404
    with override_settings(DEBUG=True, FODEE_ENABLE_MOCK_SIMULATOR=True):
        assert c.post(f"{V}/payments/{pay['id']}/simulate/", {"outcome": "succeeded"}, format="json").data["status"] == "succeeded"


# ---------------------------------------------------------------- commission, marketing, support

def test_commission_rules_are_finance_only_validated_and_audited(auth, admin, owner, restaurant):
    a = auth(admin)
    assert a.post(f"{V}/settlements/service-charge-rules/", {"percentage": "0", "fixed_amount": "0"}, format="json").status_code == 400
    assert a.post(f"{V}/settlements/service-charge-rules/", {"percentage": "150"}, format="json").status_code == 400
    r = a.post(f"{V}/settlements/service-charge-rules/", {"restaurant": restaurant.id, "percentage": "12.5", "basis": "original_subtotal"}, format="json")
    assert r.status_code == 201
    assert a.patch(f"{V}/settlements/service-charge-rules/{r.data['id']}/", {"percentage": "9"}, format="json").status_code == 200
    assert a.delete(f"{V}/settlements/service-charge-rules/{r.data['id']}/").status_code == 204
    actions = list(AuditLog.objects.filter(action__startswith="service_charge").values_list("action", flat=True))
    assert sorted(actions) == ["service_charge.created", "service_charge.deactivated", "service_charge.updated"]
    finance = make_user("fin@fodee.test", Role.FINANCE_MANAGER)
    assert auth(finance).get(f"{V}/settlements/service-charge-rules/").status_code == 200
    assert auth(owner).get(f"{V}/settlements/service-charge-rules/").status_code == 403


def test_marketing_blog_public_only_sees_published(auth, api, admin, restaurant):
    m = make_user("mk@fodee.test", Role.MARKETING_MANAGER)
    c = auth(m)
    draft = c.post(f"{V}/marketing/blog/", {"title": "Best Burgers in Phoenix", "content": "...", "restaurant": restaurant.id}, format="json")
    pub = c.post(f"{V}/marketing/blog/", {"title": "Taco Tuesday Guide", "content": "...", "status": "published"}, format="json")
    assert draft.status_code == 201 and pub.status_code == 201 and pub.data["published_at"]
    assert draft.data["slug"] == "best-burgers-in-phoenix"
    assert [p["slug"] for p in api.get(f"{V}/marketing/blog/").data["results"]] == ["taco-tuesday-guide"]
    assert api.get(f"{V}/marketing/blog/best-burgers-in-phoenix/").status_code == 404
    assert api.post(f"{V}/marketing/blog/", {"title": "x", "content": "y"}, format="json").status_code == 401
    assert len(c.get(f"{V}/marketing/blog/").data["results"]) == 2


def test_campaign_publishing_needs_a_url(auth, restaurant):
    m = make_user("mk2@fodee.test", Role.MARKETING_MANAGER)
    c = auth(m)
    made = c.post(f"{V}/marketing/campaigns/", {"restaurant": restaurant.id, "title": "Joe's Reel", "platform": "instagram", "segment": "asu"}, format="json")
    assert made.status_code == 201
    cid = made.data["id"]
    assert c.patch(f"{V}/marketing/campaigns/{cid}/", {"status": "published"}, format="json").status_code == 400
    ok = c.patch(f"{V}/marketing/campaigns/{cid}/", {"status": "published", "published_url": "https://instagram.com/p/abc"}, format="json")
    assert ok.status_code == 200 and ok.data["published_at"]


def test_customer_cannot_manage_marketing(auth, customer):
    assert auth(customer).post(f"{V}/marketing/campaigns/", {"title": "x", "platform": "tiktok"}, format="json").status_code == 403


def test_support_internal_notes_are_hidden_from_customers(auth, customer, admin):
    c = auth(customer)
    t = c.post(f"{V}/support/tickets/", {"subject": "Wrong charge", "category": "payment_dispute", "message": "Charged twice"}, format="json")
    assert t.status_code == 201
    tid = t.data["id"]
    assert auth(admin).post(f"{V}/support/tickets/{tid}/reply/", {"body": "Checking with finance", "is_internal": True}, format="json").status_code == 201
    assert auth(admin).post(f"{V}/support/tickets/{tid}/reply/", {"body": "We are looking into it"}, format="json").status_code == 201
    assert [m["body"] for m in c.get(f"{V}/support/tickets/{tid}/").data["messages"]] == ["Charged twice", "We are looking into it"]
    assert len(auth(admin).get(f"{V}/support/tickets/{tid}/").data["messages"]) == 3
    assert c.patch(f"{V}/support/tickets/{tid}/", {"status": "closed"}, format="json").status_code == 403
    stranger = make_user("x@x.test")
    assert auth(stranger).get(f"{V}/support/tickets/{tid}/").status_code == 404


def test_multi_city_config_is_data_not_code(auth, admin, ranchi, phoenix):
    r = auth(admin).post(f"{V}/restaurants/", {"name": "Chai Point", "owner_email": "chai@owner.test"}, format="json")
    b = auth(admin).post(f"{V}/restaurants/branches/", {"restaurant": r.data["id"], "city": ranchi.id, "address": "Main Rd"}, format="json")
    assert b.data["currency"] == "INR" and b.data["city_slug"] == "ranchi"
    ranchi.is_active = False
    ranchi.save()
    again = auth(admin).post(f"{V}/restaurants/branches/", {"restaurant": r.data["id"], "city": ranchi.id, "address": "Other Rd"}, format="json")
    assert again.status_code == 400  # a city that is not open yet cannot take branches


def test_inactive_cities_are_hidden_from_public(api, phoenix, ranchi):
    ranchi.is_active = False
    ranchi.save()
    assert [c["slug"] for c in api.get(f"{V}/locations/cities/").data] == ["phoenix"]


def test_openapi_schema_and_docs_render(api):
    assert api.get("/api/schema/").status_code == 200
    assert api.get("/api/docs/").status_code == 200


def test_health_endpoint_is_public(api):
    r = api.get(f"{V}/health/")
    assert r.status_code == 200 and r.data == {"status": "ok", "database": "up"}


def test_ping_needs_no_database_or_login(client):
    r = client.get("/api/v1/ping/")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_bootstrap_admin_creates_once_and_validates(monkeypatch, db):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    from apps.system.models import Role, User

    monkeypatch.setenv("ADMIN_EMAIL", "Owner@Example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "a-long-secret-1")
    call_command("bootstrap_admin"); call_command("bootstrap_admin")
    u = User.objects.get(email="owner@example.com")
    assert u.role == Role.SUPER_ADMIN and u.check_password("a-long-secret-1") and User.objects.count() == 1
    monkeypatch.setenv("ADMIN_EMAIL", "x@example.com"); monkeypatch.setenv("ADMIN_PASSWORD", "short")
    with pytest.raises(CommandError):
        call_command("bootstrap_admin")


def test_database_url_is_parsed(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u%40x:p%2Fw@ep-abc-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require")
    from config.settings.base import _database_from_env

    cfg = _database_from_env()
    assert (cfg["USER"], cfg["PASSWORD"], cfg["NAME"], cfg["PORT"]) == ("u@x", "p/w", "neondb", "5432")
    assert cfg["OPTIONS"] == {"sslmode": "require"} and cfg["DISABLE_SERVER_SIDE_CURSORS"] is True
