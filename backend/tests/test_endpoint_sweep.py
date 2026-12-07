"""Automated sweep of EVERY API route with EVERY role and method.

Guarantees checked on all routes: no server error (500), anonymous users cannot reach protected routes, and
customer-level users cannot reach staff-only routes. New routes are picked up automatically.
"""
import re

import pytest
from django.core.management import call_command
from django.urls import get_resolver
from rest_framework.test import APIClient

from apps.system.models import User

pytestmark = pytest.mark.django_db
METHODS = ["get", "post", "put", "patch", "delete"]
ROLES = ["anon", "customer@", "student@", "owner1@", "owner2@", "finance@", "pending@", "admin@"]

# (method, path regex) pairs an anonymous visitor may call.
PUBLIC = [("get", r"^/api/v1/(health|ping|locations/cities|discounts/offers|restaurants|menu/(categories|items)|discounts/rules|reviews)/"),
          ("get", r"^/api/v1/restaurants/[^/]+/$"), ("get", r"^/api/v1/marketing/blog/"),
          ("post", r"^/api/v1/auth/(token|register|token/refresh|logout|password/forgot|password/reset|email/verify)/$"), ("post", r"^/api/v1/payments/webhooks/[^/]+/$"), ("post", r"^/api/v1/payments/reconcile/$"),
          ("get", r"^/api/(schema|docs)/$")]
# Routes customers must never use for anything: staff/admin areas.
STAFF_ONLY = [r"^/api/v1/admin/", r"^/api/v1/marketing/(campaigns|media)/", r"^/api/v1/settlements/service-charge-rules/"]


def routes():
    out = []
    def walk(pats, prefix=""):
        for p in pats:
            s = prefix + str(p.pattern)
            if hasattr(p, "url_patterns"):
                walk(p.url_patterns, s)
            else:
                s = s.replace("^", "").replace("$", "")
                if "format" in s or s.startswith("django-admin") or not s.endswith("/"):
                    continue
                s = re.sub(r"\(\?P<(pk|slug)>\[/\.\]\+\)", "1", s).replace("<str:provider>", "mock").replace("\\.(?P<format>[a-z0-9]+)/?", "")
                out.append("/" + s)
    walk(get_resolver().url_patterns)
    return sorted(set(out))


@pytest.fixture
def seeded(db):
    call_command("seed_initial"); call_command("seed_demo")


def client_for(role):
    c = APIClient()
    if role != "anon":
        c.force_authenticate(User.objects.get(email__startswith=role))
    return c


def is_public(method, path): return any(m == method and re.search(rx, path) for m, rx in PUBLIC)


@pytest.mark.parametrize("role", ROLES)
def test_no_route_returns_a_server_error(seeded, role):
    c, bad = client_for(role), []
    for path in routes():
        for m in METHODS:
            r = getattr(c, m)(path, {}, format="json")
            if r.status_code >= 500:
                bad.append(f"{role} {m.upper()} {path} -> {r.status_code}")
    assert not bad, "\n".join(bad)


def test_anonymous_cannot_reach_protected_routes(seeded):
    c, bad = client_for("anon"), []
    for path in routes():
        for m in METHODS:
            if is_public(m, path): continue
            r = getattr(c, m)(path, {}, format="json")
            if r.status_code not in (401, 405):
                bad.append(f"{m.upper()} {path} -> {r.status_code}")
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("role", ["customer@", "student@", "owner1@"])
def test_non_staff_cannot_use_staff_routes(seeded, role):
    c, bad = client_for(role), []
    for path in routes():
        if not any(re.search(rx, path) for rx in STAFF_ONLY): continue
        for m in METHODS:
            r = getattr(c, m)(path, {}, format="json")
            if r.status_code not in (403, 405):
                bad.append(f"{role} {m.upper()} {path} -> {r.status_code}")
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("role", ["admin@", "finance@", "owner1@", "customer@"])
def test_deleting_and_editing_real_records_never_crashes(seeded, role):
    """Real ids from the seed data: deleting a menu item used on a bill, a rule that was applied, etc. must be a clean 4xx."""
    from django.db import transaction
    c, bad = client_for(role), []
    collections = [p for p in routes() if not p.endswith("/1/") and p.count("/") >= 4 and "webhooks" not in p and "auth" not in p]
    for path in collections:
        r = c.get(path)
        if r.status_code != 200: continue
        data = r.json()
        rows = data.get("results", []) if isinstance(data, dict) else data
        for row in rows[:25]:
            if not isinstance(row, dict): continue
            key = row.get("slug") if path.endswith(("restaurants/", "blog/")) else row.get("id")
            if key is None: continue
            for m, body in (("delete", None), ("patch", {}), ("put", {})):
                with transaction.atomic():
                    resp = getattr(c, m)(f"{path}{key}/", body, format="json")
                    transaction.set_rollback(True)
                if resp.status_code >= 500:
                    bad.append(f"{role} {m.upper()} {path}{key}/ -> {resp.status_code}")
    assert not bad, "\n".join(sorted(set(bad)))
