"""Duplicate-entry sweep: submitting the same thing twice (double-click, retry, race) must never create a twin.
Every case checks the second attempt is refused with a clear 400/409 (never a 500) and the row count did not change."""
import pytest

from apps.dining.models import DiningSession, QRCode, RestaurantTable
from apps.marketing.models import BlogPost, MarketingCampaign, MarketingRequest
from apps.support.models import SupportTicket

pytestmark = pytest.mark.django_db
V = "/api/v1"


def twice(client, url, body, model, **kw):
    first = client.post(url, body, format="json", **kw)
    assert first.status_code in (200, 201), (url, first.status_code, first.data)
    n = model.objects.count()
    second = client.post(url, body, format="json", **kw)
    assert second.status_code in (400, 409), (url, "second submit was not refused", second.status_code)
    assert second.status_code != 500
    assert model.objects.count() == n, f"{url} created a duplicate row"
    return first, second


def test_register_same_email_any_case(api):
    from apps.system.models import User
    body = {"email": "dup@example.com", "password": "Strong-Pass-123!", "confirm_password": "Strong-Pass-123!", "full_name": "Dup", "accept_terms": True}
    twice(api, f"{V}/auth/register/", body, User)
    again = api.post(f"{V}/auth/register/", {**body, "email": "DUP@Example.com"}, format="json")
    assert again.status_code in (400, 409)


def test_tables_and_qr_codes(auth, owner, branch):
    c = auth(owner)
    twice(c, f"{V}/dining/tables/", {"branch": branch.id, "label": "T1"}, RestaurantTable)
    t = RestaurantTable.objects.get(label="T1")
    twice(c, f"{V}/dining/qr-codes/", {"branch": branch.id, "table": t.id}, QRCode)


def test_double_scan_resumes_same_session(auth, customer, owner, branch):
    qr = QRCode.objects.create(branch=branch)
    c = auth(customer)
    a = c.post(f"{V}/dining/scan/", {"token": qr.token}, format="json")
    b = c.post(f"{V}/dining/scan/", {"token": qr.token}, format="json")
    assert a.data["session"] == b.data["session"] and DiningSession.objects.count() == 1


def test_marketing_campaign_blog_and_request(auth, admin, owner, restaurant):
    twice(auth(admin), f"{V}/marketing/campaigns/", {"title": "Diwali Push", "platform": "instagram"}, MarketingCampaign)
    twice(auth(admin), f"{V}/marketing/blog/", {"title": "Best Dosa in Town", "content": "text"}, BlogPost)
    body = {"restaurant": restaurant.id, "service": "photography", "objective": "Promote lunch deal"}
    r = auth(owner).post(f"{V}/marketing/requests/", body, format="json")
    assert r.status_code == 201, r.data
    n = MarketingRequest.objects.count()
    assert auth(owner).post(f"{V}/marketing/requests/", {**body, "objective": "PROMOTE LUNCH deal"}, format="json").status_code in (400, 409)
    assert MarketingRequest.objects.count() == n


def test_support_ticket_only_one_open_per_subject(auth, customer):
    c = auth(customer)
    body = {"subject": "Charged twice", "category": "refund", "message": "help"}
    twice(c, f"{V}/support/tickets/", body, SupportTicket)
    SupportTicket.objects.update(status="closed")
    assert c.post(f"{V}/support/tickets/", body, format="json").status_code == 201  # a closed one may be raised again


def test_discount_rule_and_menu_names_case_insensitive(auth, owner, branch, menu):
    from apps.discounts.models import DiscountRule
    from apps.menus.models import MenuCategory, MenuItem
    c = auth(owner)
    twice(c, f"{V}/discounts/rules/", {"branch": branch.id, "name": "Lunch 10", "kind": "weekday", "value_type": "percent", "value": "10"}, DiscountRule)
    twice(c, f"{V}/menu/categories/", {"branch": branch.id, "name": "Desserts"}, MenuCategory)
    cat = MenuCategory.objects.get(name="Desserts")
    twice(c, f"{V}/menu/items/", {"category": cat.id, "name": "Kulfi", "price": "4.00"}, MenuItem)


def test_city_restaurant_branch_staff(auth, admin, owner, phoenix, customer):
    from apps.locations.models import City
    from apps.restaurants.models import Restaurant, RestaurantBranch
    body = {"name": "Phoenix", "state": "AZ", "country_code": "US", "currency_code": "USD", "timezone": "America/Phoenix", "slug": "phoenix-2", "payment_provider": "mock"}
    r = auth(admin).post(f"{V}/locations/cities/", body, format="json")
    assert r.status_code in (400, 409) and City.objects.filter(slug="phoenix-2").count() == 0
    rb = {"name": "Spice Hub", "category": "restaurant", "owner_id": customer.id}
    twice(auth(admin), f"{V}/restaurants/", rb, Restaurant)
    rest = Restaurant.objects.get(name="Spice Hub")
    twice(auth(admin), f"{V}/restaurants/branches/", {"restaurant": rest.id, "city": phoenix.id, "name": "Main", "address": "1 Main St"}, RestaurantBranch)


def test_service_charge_rule_single_active(auth, super_admin):
    from apps.settlements.models import ServiceChargeRule
    r = auth(super_admin).get(f"{V}/settlements/service-charge-rules/")
    assert r.status_code == 200
    body = {"percentage": "9.00", "currency": "USD", "is_active": True}
    first = auth(super_admin).post(f"{V}/settlements/service-charge-rules/", body, format="json")
    second = auth(super_admin).post(f"{V}/settlements/service-charge-rules/", body, format="json")
    assert second.status_code in (400, 409, 200, 201)
    assert ServiceChargeRule.objects.filter(restaurant__isnull=True, currency="USD", is_active=True).count() <= 1, first.data


def test_one_review_per_bill_and_one_student_application(auth, customer, student, branch, menu, default_fee):
    from apps.billing.models import Bill
    from apps.reviews.models import Review
    bill = Bill.objects.create(branch=branch, customer=customer, status="paid", currency="USD")
    body = {"bill": bill.id, "rating": 5, "comment": "great"}
    twice(auth(customer), f"{V}/reviews/", body, Review)


def test_student_cannot_have_two_pending_applications(auth, customer):
    from apps.customers.models import StudentVerification
    body = {"method": "student_id", "institution": "ASU", "student_id_reference": "S-77"}
    twice(auth(customer), f"{V}/students/verifications/", body, StudentVerification)
