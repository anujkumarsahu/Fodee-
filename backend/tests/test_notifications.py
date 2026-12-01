"""Users are told about the things that matter (in-app + email), and a broken mail server never breaks the action."""
from unittest import mock

from django.core import mail

from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.payments.services import initiate_payment, process_webhook

from .test_payment_flow import hook, priced  # noqa: F401  (pytest fixture re-used by name)

V = "/api/v1"


def titles(user):
    return list(Notification.objects.filter(user=user).values_list("title", flat=True))


def test_notify_creates_in_app_note_and_sends_email_after_commit(customer, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        notify(customer, "Hello", "Body text")
    assert titles(customer) == ["Hello"]
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [customer.email] and "Body text" in mail.outbox[0].body


def test_inactive_user_gets_nothing(customer):
    customer.is_active = False
    assert notify(customer, "x") is None and not Notification.objects.exists()


def test_mail_failure_never_breaks_the_caller(customer, django_capture_on_commit_callbacks):
    with mock.patch("apps.notifications.services.send_mail", side_effect=OSError("smtp down")):
        with django_capture_on_commit_callbacks(execute=True):
            notify(customer, "Still saved")
    assert titles(customer) == ["Still saved"]


def test_successful_payment_notifies_customer_and_restaurant(priced, customer, django_capture_on_commit_callbacks):
    p = initiate_payment(priced, customer, "k-notify")
    with django_capture_on_commit_callbacks(execute=True):
        process_webhook("mock", *hook(p))
    assert "Payment confirmed" in titles(customer)
    assert "New paid bill" in titles(priced.branch.restaurant.owner)
    assert {m.to[0] for m in mail.outbox} == {customer.email, priced.branch.restaurant.owner.email}


def test_replayed_webhook_does_not_notify_twice(priced, customer, django_capture_on_commit_callbacks):
    p = initiate_payment(priced, customer, "k-notify2")
    with django_capture_on_commit_callbacks(execute=True):
        process_webhook("mock", *hook(p))
        process_webhook("mock", *hook(p))
    assert titles(customer).count("Payment confirmed") == 1


def test_student_decision_notifies_the_student(auth, customer, admin):
    c, a = auth(customer), auth(admin)
    vid = c.post(f"{V}/students/verifications/", {"method": "university_email", "university_email": "me@asu.edu", "institution": "ASU"}, format="json").data["id"]
    a.post(f"{V}/students/verifications/{vid}/approve/")
    assert "Student discounts unlocked" in titles(customer)


def test_restaurant_status_change_notifies_owner(auth, admin, restaurant):
    auth(admin).post(f"{V}/restaurants/{restaurant.slug}/suspend/", {"reason": "Policy"}, format="json")
    assert any("suspended" in t for t in titles(restaurant.owner))


def test_support_reply_notifies_customer_but_internal_notes_do_not(auth, customer, admin):
    c, a = auth(customer), auth(admin)
    tid = c.post(f"{V}/support/tickets/", {"category": "other", "subject": "Help", "message": "Please"}, format="json").data["id"]
    a.post(f"{V}/support/tickets/{tid}/reply/", {"body": "Staff-only", "is_internal": True}, format="json")
    assert not titles(customer)
    a.post(f"{V}/support/tickets/{tid}/reply/", {"body": "We fixed it"}, format="json")
    assert titles(customer) == ["Reply to your request: Help"]


def test_notifications_endpoint_is_private_and_markable(auth, customer, student):
    notify(customer, "Mine", email=False)
    notify(student, "Theirs", email=False)
    c = auth(customer)
    rows = c.get(f"{V}/notifications/").data["results"]
    assert [r["title"] for r in rows] == ["Mine"]
    assert c.patch(f"{V}/notifications/{rows[0]['id']}/", {"is_read": True}, format="json").data["is_read"] is True
    assert c.post(f"{V}/notifications/mark_all_read/").status_code == 200
