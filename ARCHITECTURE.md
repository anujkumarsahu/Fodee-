# Fodee architecture

## Principles
1. **The backend owns the money.** Prices, discounts, tax, fees and payment status are computed and stored server-side. The frontend only displays them.
2. **Permissions are enforced in the API**, never only in the UI (role checks + object-level scoping to the user's restaurants).
3. **Money history is immutable.** Bills freeze a pricing snapshot; payments freeze the service-charge snapshot; settlement lines are append-only; refunds are negative lines.
4. **Cities are data.** Currency, timezone, tax and payment provider live on `City`; adding one needs no code change.
5. **Business rules still undecided are settings**, not hard-coded (see README table).

## Backend (`backend/`)
```
config/        settings (base/development/production/test), urls, celery
common/        money (Decimal, ROUND_HALF_UP), permissions, scoping, exceptions, base models
apps/
  system/      users, roles, auth (cookie refresh), audit log, admin dashboard, health
  locations/   City + seed commands (seed_initial, seed_demo)
  restaurants/ Restaurant, Branch, staff, approval workflow
  menus/       categories, items, images
  discounts/   rules + services.py (THE discount engine)
  dining/      tables, QR codes, dining sessions
  billing/     bills, line items, pricing snapshot, services.py
  payments/    gateway abstraction (mock), idempotent checkout, signed webhook, refunds
  settlements/ service-charge rules, immutable ledger, payout batches
  customers/   profiles, student verification
  marketing/ reviews/ support/ notifications/
tests/         pytest (engine, payment flow, API/permissions)
```
Request path: `api.py` (serializer + viewset) → `services.py` (business logic, transactions) → models. Keep logic out of serializers/views.

### Payment sequence
`price_bill` (engine → snapshot) → `initiate_payment` (Idempotency-Key, one live payment per bill) → gateway → **signed webhook** `process_webhook` (idempotent by event id; amount/currency verified) → `record_payment_settlement` (fee frozen) → `create_batch` → payout status transitions. Refund requests also require an `Idempotency-Key`; each provider adapter must honor the stable provider key. Refund adjustments stay unbatched until they can be offset by a positive payout.

### Auth
Access JWT (15 min) returned in JSON and held in memory. Refresh token is an **HttpOnly SameSite=Lax cookie** scoped to `/api/v1/auth/`; web calls must send `X-Fodee-Client: web` (CSRF defence). Native clients send `X-Fodee-Client: native` and receive the refresh token in the body. Refresh rotates and blacklists.

## Frontend (`frontend/src/`)
```
app/         router (lazy routes), layouts (customer + portal), role guards
components/  ui kit (Button, Input, Modal, DataTable→cards on phones…), shared, Skeleton, QrScanner, ErrorBoundary
features/    one folder per area: customers, dining, payments, restaurants/portal, menus, discounts, admin, marketing, support, notifications, reviews, auth
lib/         api (fetch wrapper, refresh, pagination), format, hooks
store/       auth (Zustand)
```
Server state → TanStack Query. Forms → react-hook-form + zod (auth) or controlled modals. `list()` follows pagination so tables never truncate.

## Adding things
- **New city:** Admin → Cities.
- **New payment provider:** implement the gateway interface in `apps/payments/gateways.py`, register it, set `City.payment_provider`.
- **New discount kind:** add to `DiscountRule.Kind`, extend the engine in `apps/discounts/services.py`, add a test in `tests/test_discount_engine.py`.
- **New screen:** create `features/<area>/Page.tsx`, add a lazy route in `app/router.tsx` and a nav item.

## Quality gates
`make test` / CI: ruff, migration check, pytest (80), eslint, tsc, vitest, production build. Browser E2E (`scripts/e2e.sh`, 12 tests) and the responsive audit (`e2e/responsive.cjs`, every screen × phone/tablet/desktop) run on demo data.
