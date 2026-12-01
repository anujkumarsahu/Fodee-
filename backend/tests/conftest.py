from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.customers.models import StudentVerification
from apps.discounts.models import DiscountRule
from apps.locations.models import City
from apps.menus.models import MenuCategory, MenuItem
from apps.restaurants.models import Restaurant, RestaurantBranch
from apps.settlements.models import ServiceChargeRule
from apps.system.models import Role, User

PASSWORD = "Str0ng-Pass-123"


@pytest.fixture
def phoenix(db):
    return City.objects.create(
        slug="phoenix", name="Phoenix", state="Arizona", country_code="US", country_name="United States",
        currency_code="USD", timezone="America/Phoenix", tax_rate_percent=Decimal("10.00"), payment_provider="mock",
    )


@pytest.fixture
def ranchi(db):
    return City.objects.create(
        slug="ranchi", name="Ranchi", state="Jharkhand", country_code="IN", country_name="India",
        currency_code="INR", timezone="Asia/Kolkata", tax_rate_percent=Decimal("5.00"), payment_provider="mock",
    )


def make_user(email, role=Role.CUSTOMER, **kw):
    return User.objects.create_user(email, password=PASSWORD, full_name=email.split("@")[0], role=role, **kw)


@pytest.fixture
def super_admin(db):
    return make_user("root@fodee.test", Role.SUPER_ADMIN)


@pytest.fixture
def admin(db):
    return make_user("admin@fodee.test", Role.ADMIN)


@pytest.fixture
def customer(db):
    return make_user("cust@fodee.test")


@pytest.fixture
def student(db):
    u = make_user("stud@asu.test")
    StudentVerification.objects.create(
        user=u, method="university_email", university_email="stud@asu.edu", status="approved"
    )
    return u


@pytest.fixture
def owner(db):
    return make_user("owner@joe.test", Role.RESTAURANT_OWNER)


@pytest.fixture
def restaurant(db, owner, phoenix):
    r = Restaurant.objects.create(owner=owner, name="Joe's Grill", status="approved", category="restaurant")
    return r


@pytest.fixture
def branch(restaurant, phoenix):
    return RestaurantBranch.objects.create(restaurant=restaurant, city=phoenix, name="Downtown", address="1 Main St")


@pytest.fixture
def menu(branch):
    cat = MenuCategory.objects.create(branch=branch, name="Mains")
    burger = MenuItem.objects.create(category=cat, name="Burger", price=Decimal("60.00"))
    fries = MenuItem.objects.create(category=cat, name="Fries", price=Decimal("20.00"))
    return {"category": cat, "burger": burger, "fries": fries}


@pytest.fixture
def default_fee(db):
    return ServiceChargeRule.objects.create(percentage=Decimal("10.00"), basis="discounted_subtotal")


def rule(branch, **kw):
    defaults = dict(branch=branch, name="Rule", kind="weekday", value_type="percent", value=Decimal("10"))
    defaults.update(kw)
    return DiscountRule.objects.create(**defaults)


@pytest.fixture
def make_rule():
    return rule


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def auth():
    def _auth(user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    return _auth
