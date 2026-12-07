#!/usr/bin/env python3
"""HTTP load test of the whole pay-at-table journey (real server, real PostgreSQL).

Each virtual customer repeats: staff creates a bill -> customer looks it up -> prices it -> starts checkout (idempotent)
-> signed provider webhook arrives -> customer polls the payment -> receipt. Run via scripts/load.sh."""
import hashlib, hmac, json, os, statistics, sys, threading, time, uuid
import requests

BASE = os.environ.get("BASE", "http://127.0.0.1:8001/api/v1")
USERS = int(os.environ.get("USERS", "30"))
SECONDS = int(os.environ.get("SECONDS", "30"))
SECRET = os.environ.get("MOCK_WEBHOOK_SECRET", "mock-webhook-secret")
PW = "Demo-Pass-123"

lat: dict[str, list[float]] = {}
errors: list[str] = []
lock = threading.Lock()
journeys = 0


def timed(name, fn):
    t = time.perf_counter()
    r = fn()
    with lock:
        lat.setdefault(name, []).append((time.perf_counter() - t) * 1000)
        if r.status_code >= 400:
            errors.append(f"{name} {r.status_code} {r.text[:120]}")
    return r


def login(email):
    r = requests.post(f"{BASE}/auth/token/", json={"email": email, "password": PW}, timeout=30)
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["access"]}


def vu(i, owner_h, branch, items, seconds, ready):
    global journeys
    s = requests.Session()
    h = login(f"load{i}@demo.fodee")  # sign-in cost is excluded from the timed run
    ready.wait()
    deadline = time.time() + seconds
    while time.time() < deadline:
        b = timed("create bill (staff)", lambda: s.post(f"{BASE}/billing/bills/", headers=owner_h, json={"branch": branch, "items": [{"menu_item_id": items[i % len(items)], "quantity": 1 + i % 3}, {"name": f"Load {uuid.uuid4().hex[:8]}", "unit_price": "1.00", "quantity": 1}]}, timeout=30))
        if b.status_code >= 400: continue
        bill = b.json()
        timed("look up bill (customer)", lambda: s.get(f"{BASE}/billing/bills/lookup/?number={bill['bill_number']}", headers=h, timeout=30))
        pr = timed("price bill with discounts", lambda: s.post(f"{BASE}/billing/bills/{bill['id']}/price/", headers=h, timeout=30))
        if pr.status_code >= 400: continue
        co = timed("start checkout", lambda: s.post(f"{BASE}/payments/checkout/", headers={**h, "Idempotency-Key": str(uuid.uuid4())}, json={"bill": bill["id"]}, timeout=30))
        if co.status_code >= 400: continue
        p = co.json()
        body = json.dumps({"event_id": str(uuid.uuid4()), "type": "payment.succeeded", "provider_reference": p["provider_reference"], "amount": p["amount"], "currency": p["currency"]}).encode()
        sig = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        timed("signed webhook (provider)", lambda: s.post(f"{BASE}/payments/webhooks/mock/", data=body, headers={"Content-Type": "application/json", "X-Fodee-Signature": sig}, timeout=30))
        timed("poll payment status", lambda: s.get(f"{BASE}/payments/{p['id']}/", headers=h, timeout=30))
        timed("receipt", lambda: s.get(f"{BASE}/payments/{p['id']}/receipt/", headers=h, timeout=30))
        with lock: journeys += 1


if __name__ == "__main__":
    owner_h = login("owner1@demo.fodee")
    branch = requests.get(f"{BASE}/restaurants/branches/", headers=owner_h, timeout=30).json()
    branch = (branch["results"] if isinstance(branch, dict) else branch)[0]["id"]
    it = requests.get(f"{BASE}/menu/items/?category__branch={branch}", headers=owner_h, timeout=30).json()
    items = [x["id"] for x in (it["results"] if isinstance(it, dict) else it)]
    ready = threading.Barrier(USERS + 1)
    th = [threading.Thread(target=vu, args=(i, owner_h, branch, items, SECONDS, ready)) for i in range(USERS)]
    [t.start() for t in th]; ready.wait(); t0 = time.time(); [t.join() for t in th]
    el = time.time() - t0
    n = sum(len(v) for v in lat.values())
    print(f"\nUSERS={USERS} duration={el:.0f}s requests={n} throughput={n/el:.1f} req/s complete_journeys={journeys} ({journeys/el*60:.0f}/min) errors={len(errors)}")
    print(f"{'step':32}{'count':>7}{'p50 ms':>9}{'p95 ms':>9}{'max ms':>9}")
    for k, v in lat.items():
        v.sort(); print(f"{k:32}{len(v):>7}{statistics.median(v):>9.0f}{v[int(len(v)*.95)-1]:>9.0f}{v[-1]:>9.0f}")
    for e in errors[:8]: print("ERR", e)
    sys.exit(1 if errors else 0)
