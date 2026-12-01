# Fodee

Dine-in discount marketplace. Customers browse food joints, see menus and offers, and pay the bill through Fodee to unlock discounts (weekday, happy hour, student). Fodee pays the food joint after deducting its service charge. Launch city: **Phoenix, USA**; **Ranchi, India** is configured but inactive. New cities are data, not code.

Built from *FODEE Project Master Blueprint & SRS v1.0*.

| Layer | Stack |
|---|---|
| Backend | Python 3.12, Django 5.2, DRF, simplejwt, drf-spectacular, django-filter, Celery + Redis, PostgreSQL |
| Frontend | React 18, Vite, TypeScript (strict), Tailwind, React Router, TanStack Query, Zustand, react-hook-form + zod, PWA |
| Deploy | Docker Compose: Postgres, Redis, API (gunicorn), Celery worker, Nginx |

For the full feature-change summary and a step-by-step Windows/WSL setup, see [PROJECT_CHANGES_AND_SETUP.md](./PROJECT_CHANGES_AND_SETUP.md).

## Run with Docker
```bash
cp .env.example .env      # set DJANGO_SECRET_KEY, POSTGRES_PASSWORD, MOCK_WEBHOOK_SECRET
docker compose up --build
```
App: http://localhost:8080 · API docs: http://localhost:8080/api/docs/ · Django admin: /admin/

The API container migrates and seeds on start (Phoenix, Ranchi, default 10% service charge). Create the first admin:
```bash
docker compose exec backend python manage.py createsuperuser
```
Then set that user's role to `super_admin` in /admin/ so the Fodee admin panel opens.

To try payments without a real gateway, in local development set `FODEE_ENABLE_MOCK_SIMULATOR=true` and `VITE_ENABLE_SIMULATOR=true` in `.env` (demo only) and rebuild; the payment result page then shows simulate success/failure buttons. The backend forces the simulator off when `DEBUG` is false.

### Real payment providers

Hosted Stripe Checkout and Razorpay Standard Checkout are available, but mock remains the safe default. Configure a city to use a real provider only after its merchant account and webhook are set up:

- Phoenix (USD): set `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`, then set `FODEE_US_PAYMENT_PROVIDER=stripe`.
- Ranchi (INR): set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`, then set `FODEE_IN_PAYMENT_PROVIDER=razorpay`.
- Run `python manage.py seed_initial` to apply the provider setting to the seeded cities. Ranchi is seeded inactive; configure its provider before activating it.
- Stripe Checkout uses the methods available to the merchant account (optionally configured by `STRIPE_PAYMENT_METHOD_TYPES`). Razorpay checkout can show cards, UPI/UPI QR and net banking as enabled and eligible for the account.
- Register `https://<backend-host>/api/v1/payments/webhooks/stripe/` in Stripe for `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `checkout.session.expired`, `refund.created`, and `refund.updated`. Register `https://<backend-host>/api/v1/payments/webhooks/razorpay/` in Razorpay for `payment.captured`, `payment.failed`, `refund.created`, `refund.processed`, and `refund.failed`. Put each endpoint's signing secret in the matching environment variable.

Never put provider secrets in frontend variables. Checkout credentials sent to the browser are publishable keys/order data only. Payment success is still confirmed only by a verified provider webhook. Real sandbox/live checkout and webhook delivery require merchant credentials; a passing local test suite does not certify either provider account or production capacity.

## Run locally (no Docker)
```bash
cd backend && python -m venv .venv && . .venv/bin/activate
pip install -r requirements/dev.txt
python manage.py migrate && python manage.py createcachetable && python manage.py seed_initial && python manage.py runserver
cd ../frontend && npm install && npm run dev      # http://localhost:5173, proxies /api to :8000
```
Quality gates (also run in GitHub Actions, `.github/workflows/ci.yml`):
```bash
make test            # ruff, pytest (80), eslint, typecheck, vitest, build
bash scripts/e2e.sh  # 12 browser tests on demo data (needs `npm i playwright`)
node e2e/responsive.cjs   # every screen at phone/tablet/desktop; fails on overflow or console errors
```
Load demo data (restaurants, menus, discounts, one paid bill, demo users) with `python manage.py seed_demo` (all demo passwords: `Demo-Pass-123`; admin@demo.fodee, owner1@demo.fodee, customer@demo.fodee, student@demo.fodee). See `ARCHITECTURE.md` for how the code is organised.

## How the main flow works
1. Admin onboards a food joint (Admin → Food joints), approves it. Owner/staff add menu items, photos, prices and discounts in the Restaurant portal.
2. Restaurant creates a **bill** for the table (Portal → Bills); Fodee displays a QR code for that bill. The customer signs in, opens **Pay your bill**, and scans the QR code (or enters the bill number).
3. The backend prices the bill from the database, runs the **central discount engine** (restaurant-local time, weekday, happy hour, student, stacking policy), adds tax, and freezes a pricing snapshot.
4. Customer pays; the gateway's **signed webhook** is the only thing that confirms payment (idempotent, amount/currency verified).
5. A settlement ledger line is written with the service charge frozen at payment time. Finance groups lines into payout batches and moves them pending → processing → completed → reconciled.

Rules worth knowing: the frontend never calculates money; clients cannot set prices; paid bills are never repriced; refunds create negative ledger lines; admin actions are audit-logged; restaurant users only see their own data.

## Business decisions still open (SRS §23)
Implemented as configurable defaults so they can change without rewrites:

| Decision | Current default | Where |
|---|---|---|
| Discount stacking | `sequential` (spec example: $100 → 20% → 5% = $76) | `FODEE_DISCOUNT_STACKING_POLICY` |
| Service charge | 10% of discounted subtotal (placeholder) | Admin → Service charge, or env |
| Restaurant self-registration | off, admin onboarding only | `FODEE_ALLOW_RESTAURANT_SELF_REGISTRATION` |
| Payment gateway | Mock by default; hosted Stripe (US) and Razorpay (India) supported per city | `City.payment_provider`, `apps/payments/gateways` |
| Pay after dining vs pre-order, QR per table, student verification method, alcohol discounts, payout schedule, refund policy, pilot size | Dine-then-pay with restaurant-created bills; QR per branch/table; university email or student ID with admin review; no special alcohol rule; manual payout batches | needs client decision |

## Screens
Customer: home, restaurants (debounced search), restaurant detail (menu, offers, reviews), offers, pay a bill (number, QR or camera scan), payments (with review), student verification, notifications (bell badge), support, profile.
Restaurant portal: dashboard, bills, menu (with photos), discounts, settlements.
Admin: dashboard, food joints (onboard/approve/reject/suspend/delete), students, service charge, settlements, marketing, support inbox, users & roles, cities, audit log.
Phone: bottom tab bar, tables become cards, 44px touch targets, offline banner, installable PWA.

## Known gaps (be aware before production)
- **Provider integration needs sandbox validation.** Stripe and Razorpay adapters are implemented, but no merchant credentials were supplied, so end-to-end hosted checkout, webhook delivery, and provider refunds were not live-tested. Payment-method availability depends on the merchant account and country. Fodee holding customer funds may need money-transmitter / payment-aggregator licensing: confirm with counsel before going live.
- Docker images were validated for configuration, not built in CI. No load or penetration testing has been done.
- Marketing module records campaigns/media/blog posts; it does not post to TikTok/Instagram/YouTube or send flyers automatically.
- Notifications are in-app only; no email/SMS provider is wired.
- Student verification is a manual admin review.
- No dark mode, no multi-language UI yet (Hindi for Ranchi is a natural next step), and no admin screen to moderate/delete reviews.
- Menu images use local media storage; use S3-compatible storage for production.
- Set `SECURE_SSL_REDIRECT=true` once TLS terminates in front of Nginx.
