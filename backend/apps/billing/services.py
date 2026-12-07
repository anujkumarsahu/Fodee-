from django.db import transaction
from django.utils import timezone

from apps.discounts.services import calculate_discounts
from apps.menus.models import MenuItem
from apps.system.models import AuditLog
from common.exceptions import DomainError
from common.money import ZERO, percent_of, q

from .models import Bill, BillDiscount, BillItem


@transaction.atomic
def create_bill(branch, items, created_by=None, table=None) -> Bill:
    """Create an open bill. Menu-linked items take their price from the database, not the client."""
    if not branch.is_public:
        raise DomainError("This branch is not active for billing.", "branch_inactive")
    if not items:
        raise DomainError("A bill needs at least one item.", "empty_bill")
    if len(items) > 100:
        raise DomainError("A bill can have at most 100 lines.", "too_many_items")

    bill = Bill.objects.create(branch=branch, table=table, created_by=created_by, currency=branch.city.currency_code)
    subtotal = ZERO
    for raw in items:
        qty = int(raw.get("quantity", 1))
        if qty < 1 or qty > 200:
            raise DomainError("Item quantity must be between 1 and 200.", "bad_quantity")
        menu_item = None
        if raw.get("menu_item_id"):
            try:
                menu_item = MenuItem.objects.select_related("category").get(
                    pk=raw["menu_item_id"], category__branch=branch, is_available=True
                )
            except MenuItem.DoesNotExist:
                raise DomainError("Menu item not found for this branch or unavailable.", "bad_menu_item") from None
            name, unit = menu_item.name, q(menu_item.price)
        else:
            name = (raw.get("name") or "").strip()
            if not name or raw.get("unit_price") is None:
                raise DomainError("Custom items need a name and unit price.", "bad_item")
            unit = q(raw["unit_price"])
        if unit < ZERO:
            raise DomainError("Prices cannot be negative.", "bad_price")
        line = q(unit * qty)
        BillItem.objects.create(bill=bill, menu_item=menu_item, name=name, quantity=qty, unit_price=unit, line_total=line)
        subtotal += line

    bill.subtotal = q(subtotal)
    bill.discounted_subtotal = bill.subtotal
    bill.total_payable = bill.subtotal
    bill.save(update_fields=["subtotal", "discounted_subtotal", "total_payable"])
    return bill


@transaction.atomic
def price_bill(bill: Bill, customer, when=None) -> Bill:
    """Attach the customer, run the discount engine, add tax and freeze the audit snapshot.

    Paid and cancelled bills are never repriced: history is not recalculated with today's rules.
    """
    bill = Bill.objects.select_for_update(of=("self",)).select_related("branch__city").get(pk=bill.pk)
    bill.expire_if_needed()
    if bill.status == Bill.Status.EXPIRED:
        raise DomainError("This bill has expired. Ask the restaurant to reissue it.", "bill_expired")
    if bill.status in (Bill.Status.PAID, Bill.Status.CANCELLED):
        raise DomainError("This bill can no longer be repriced.", "bill_closed")
    if bill.customer_id and customer and bill.customer_id != customer.id:
        raise DomainError("This bill belongs to another customer.", "bill_claimed")

    result = calculate_discounts(bill.branch, bill.subtotal, customer, when)
    tax_rate = bill.branch.city.tax_rate_percent
    tax = percent_of(result.discounted_subtotal, tax_rate)

    bill.discounts.all().delete()
    for a in result.applied:
        BillDiscount.objects.create(
            bill=bill, rule_id=a.rule_id, rule_name=a.rule_name, kind=a.kind, amount=a.amount, sequence=a.sequence
        )
    bill.customer = customer
    bill.discount_total = result.discount_total
    bill.discounted_subtotal = result.discounted_subtotal
    bill.tax_rate_percent = tax_rate
    bill.tax_total = tax
    bill.total_payable = q(result.discounted_subtotal + tax)
    bill.pricing_snapshot = {**result.snapshot(), "tax_rate_percent": str(tax_rate), "tax_total": str(tax)}
    bill.priced_at = timezone.now()
    bill.status = Bill.Status.PRICED
    bill.save()
    return bill


def cancel_bill(bill: Bill, by=None, reason=""):
    if bill.status == Bill.Status.PAID:
        raise DomainError("A paid bill cannot be cancelled; request a refund instead.", "bill_paid")
    if bill.payments.filter(status__in=["initiated", "pending"]).exists():
        raise DomainError("A payment is in progress for this bill.", "payment_in_progress")
    bill.status = Bill.Status.CANCELLED
    bill.void_reason = (reason or "")[:255]
    bill.voided_by = by
    bill.save(update_fields=["status", "void_reason", "voided_by", "updated_at"])
    AuditLog.record(by, "bill.voided", bill, {"reason": bill.void_reason})
    return bill


def reissue_bill(bill: Bill, by=None):
    """New secure link and fresh expiry for an unpaid bill. The old link stops working immediately."""
    from django.utils import timezone

    from .models import default_expiry, new_public_token
    if bill.status in (Bill.Status.PAID, Bill.Status.CANCELLED):
        raise DomainError("Only unpaid bills can be reissued.", "bill_closed")
    if bill.payments.filter(status__in=["initiated", "pending"]).exists():
        raise DomainError("A payment is in progress for this bill.", "payment_in_progress")
    bill.public_token = new_public_token()
    bill.expires_at = default_expiry()
    if bill.status == Bill.Status.EXPIRED:
        bill.status = Bill.Status.PRICED if bill.priced_at else Bill.Status.OPEN
    bill.save(update_fields=["public_token", "expires_at", "status", "updated_at"])
    AuditLog.record(by, "bill.reissued", bill, {"at": timezone.now().isoformat()})
    return bill


def recent_identical_bill(user, branch, items, table=None, within_seconds=5):
    """The open bill this user created in the last seconds with exactly the same menu items, if any (duplicate-click guard)."""
    from datetime import timedelta

    from django.utils import timezone

    if not all(i.get("menu_item_id") for i in items):
        return None
    want = {}
    for i in items:
        want[int(i["menu_item_id"])] = want.get(int(i["menu_item_id"]), 0) + int(i.get("quantity", 1))
    recent = Bill.objects.filter(created_by=user, branch=branch, table=table, status=Bill.Status.OPEN, created_at__gte=timezone.now() - timedelta(seconds=within_seconds))
    for bill in recent.prefetch_related("items"):
        have = {}
        for li in bill.items.all():
            have[li.menu_item_id] = have.get(li.menu_item_id, 0) + li.quantity
        if have == want:
            return bill
    return None
