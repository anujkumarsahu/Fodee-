"""Demo data for local walkthroughs and screenshots. Safe to re-run. Never use in production."""
import json
from datetime import time
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.billing.services import create_bill, price_bill
from apps.customers.models import StudentVerification
from apps.discounts.models import DiscountRule
from apps.locations.models import City
from apps.marketing.models import BlogPost, MarketingCampaign, MediaAsset
from apps.menus.models import MenuCategory, MenuItem
from apps.payments.gateways import MockGateway
from apps.payments.services import initiate_payment, process_webhook
from apps.restaurants.models import Restaurant, RestaurantBranch
from apps.settlements.services import create_batch
from apps.system.models import Role, User

PW = "Demo-Pass-123"
RESTAURANTS = [
    ("Desert Bloom Cafe", "cafe", "Coffee & brunch", "owner1@demo.fodee", "Tempe Town Lake Rd 12"),
    ("Saguaro Grill", "restaurant", "Southwestern", "owner2@demo.fodee", "Camelback Rd 340"),
    ("Copper Tap Room", "bar", "Craft beer & bites", "owner3@demo.fodee", "Roosevelt Row 88"),
]
MENU = {
    "Starters": [("Chips & Salsa", "5.50"), ("Loaded Nachos", "11.00")],
    "Mains": [("Green Chile Burger", "14.50"), ("Carne Asada Tacos", "13.00"), ("Veggie Bowl", "12.00")],
    "Drinks": [("Prickly Pear Lemonade", "4.50"), ("Cold Brew", "4.00")],
}


def user(email, role, name):
    u, created = User.objects.get_or_create(email=email, defaults={"full_name": name, "role": role})
    if created:
        u.set_password(PW); u.save()
    return u


class Command(BaseCommand):
    def handle(self, *a, **k):
        call_command("seed_initial")
        phoenix = City.objects.get(slug="phoenix")
        user("admin@demo.fodee", Role.SUPER_ADMIN, "Fodee Admin")
        fin = user("finance@demo.fodee", Role.FINANCE_MANAGER, "Fiona Finance")
        user("customer@demo.fodee", Role.CUSTOMER, "Casey Customer")
        stud = user("student@demo.fodee", Role.CUSTOMER, "Sam Student")
        StudentVerification.objects.get_or_create(user=stud, defaults=dict(method="university_email", institution="Arizona State University", university_email="sam@asu.edu", status="approved"))
        pend = user("pending@demo.fodee", Role.CUSTOMER, "Pat Pending")
        StudentVerification.objects.get_or_create(user=pend, defaults=dict(method="student_id", institution="Phoenix College", student_id_reference="PC-20931", status="pending"))

        first_branch = None
        for name, cat, cuisine, email, addr in RESTAURANTS:
            owner = user(email, Role.RESTAURANT_OWNER, name + " Owner")
            r, _ = Restaurant.objects.get_or_create(name=name, defaults=dict(owner=owner, category=cat, cuisine=cuisine, status="approved", contact_email=email,
                description=f"{cuisine} in the heart of Phoenix. Fresh, local and made to share."))
            if not r.slug: r.save()
            b, new = RestaurantBranch.objects.get_or_create(restaurant=r, name="Main", defaults=dict(city=phoenix, address=addr + ", Phoenix, AZ", phone="602-555-0142"))
            first_branch = first_branch or b
            if new:
                for ci, (cn, items) in enumerate(MENU.items()):
                    c = MenuCategory.objects.create(branch=b, name=cn, sort_order=ci)
                    for n, p in items: MenuItem.objects.create(category=c, name=n, price=Decimal(p), description="House favourite.")
                DiscountRule.objects.create(branch=b, name="Weekday lunch", kind="weekday", value_type="percent", value=Decimal("15"), days_of_week=[0, 1, 2, 3, 4], start_time=time(11), end_time=time(15), terms="Dine-in only.")
                DiscountRule.objects.create(branch=b, name="Happy hour", kind="happy_hour", value_type="percent", value=Decimal("20"), days_of_week=[0, 1, 2, 3, 4, 5, 6], start_time=time(0), end_time=time(23, 59), terms="Drinks & starters.")
                DiscountRule.objects.create(branch=b, name="Student bonus", kind="student", value_type="percent", value=Decimal("5"), student_only=True)
        Restaurant.objects.get_or_create(name="Mesa Taco Truck", defaults=dict(owner=User.objects.get(email="owner1@demo.fodee"), category="fast_food", status="pending", cuisine="Street tacos"))

        # One paid bill, one priced bill waiting for payment, plus a payout batch.
        b = first_branch
        if not b.bills.exists():
            items = [{"menu_item_id": i.id, "quantity": 2} for i in MenuItem.objects.filter(category__branch=b)[:2]]
            paid = price_bill(create_bill(b, items), stud)
            pay = initiate_payment(paid, stud, "demo-key-1")
            body = json.dumps({"event_id": "evt_demo_1", "type": "payment.succeeded", "provider_reference": pay.provider_reference, "amount": str(pay.amount), "currency": pay.currency}).encode()
            process_webhook("mock", body, MockGateway.sign(body))
            create_batch(b.restaurant, fin)
            create_bill(b, [{"menu_item_id": MenuItem.objects.filter(category__branch=b).first().id, "quantity": 3}])
        r0 = b.restaurant
        MediaAsset.objects.get_or_create(restaurant=r0, title="Brunch reel", defaults=dict(kind="video", url="https://example.com/brunch-reel"))
        MarketingCampaign.objects.get_or_create(restaurant=r0, title="ASU welcome-week flyer", defaults=dict(platform="flyer", segment="asu"))
        MarketingCampaign.objects.get_or_create(restaurant=r0, title="Cold brew Reel", defaults=dict(platform="instagram", segment="general"))
        BlogPost.objects.get_or_create(title="Best brunch spots near ASU", defaults=dict(content="Our picks for weekend brunch.", status="draft"))
        self.stdout.write(f"Demo ready. Password for all demo users: {PW}")
