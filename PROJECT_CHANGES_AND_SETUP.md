# Fodee: project changes and setup guide

This guide summarizes the feature and reliability work recorded for Fodee, then gives a step-by-step local setup for the common Windows + WSL + PostgreSQL workflow. It complements `README.md` (quick start) and `DEPLOY.md` (hosted deployment).

## 1. Features and changes

### Customer payments

- Added hosted Stripe Checkout for USD cities and Razorpay Standard Checkout for INR cities. The city chooses the provider; the mock gateway remains the default.
- Stripe Checkout redirects the customer to Stripe and supports returning to or resuming checkout. Razorpay opens its hosted checkout dialog.
- Checkout sends only provider-required public checkout data to the browser. Card and bank credentials are collected by the provider, not stored by Fodee.
- A payment is marked successful only after a signed provider webhook. Webhook events are deduplicated and their amount/currency are checked against the stored payment.
- Provider order creation and refunds use idempotency keys. A transient checkout failure keeps the payment attempt so retrying the same request can reuse it.
- Refunds can remain pending. They affect the payment total and settlement ledger only after the provider confirms the refund.
- The checkout can offer cards, UPI/UPI QR, net banking, or other methods only when the merchant account, country, and provider dashboard permit them.

Relevant files: `backend/apps/payments/gateways.py`, `backend/apps/payments/services.py`, `backend/apps/payments/api.py`, `backend/apps/payments/models.py`, `backend/apps/payments/migrations/0005_paymenttransaction_checkout_fields.py`, `frontend/src/features/dining/Dining.tsx`, and `frontend/src/features/payments/PaymentSuccess.tsx`.

### Bills and QR codes

- Restaurant staff can generate a bill QR code. Customers can scan the bill/table QR or enter the bill number to find and pay a bill.
- The backend computes the bill total, discounts, tax, and settlement data; client-submitted prices are not trusted.
- The existing QR camera scanner is for finding a bill. UPI QR payment is presented by Razorpay checkout if enabled on the merchant account.

Relevant files: `frontend/src/features/restaurants/portal/Bills.tsx`, `frontend/src/features/dining/Dining.tsx`, and `backend/apps/billing/`.

### Restaurant onboarding and forms

- Restaurant onboarding selects an existing account as owner, so the owner email is populated from that selected user rather than typed as a missing or arbitrary value.
- Fixed shared modal focus behavior so a parent rerender does not steal focus while users type.

Relevant files: `frontend/src/features/admin/AdminRestaurants.tsx`, `frontend/src/components/ui.tsx`, and their nearby test files.

### Student verification

- Admin review responses include applicant identity and the submitted student-ID proof reference.
- Expired verification approvals are no longer treated as active, and eligible students can reapply.

Relevant files: `backend/apps/customers/api.py`, `frontend/src/features/admin/AdminStudents.tsx`, and `frontend/src/features/customers/StudentVerification.tsx`.

### Payment and settlement safeguards

- The mock payment simulator is restricted to development and cannot be enabled in production just by setting its environment variable.
- Refund requests require an idempotency key and replay safely for the same request.
- Pending refunds reserve refundable balance. Settlement batches that would have a non-positive payout are rejected so adjustments can carry forward.
- The database-backed cache table is required when the project is configured to use Django's database cache.

Relevant files: `backend/apps/payments/`, `backend/apps/settlements/services.py`, `backend/config/settings/`, and `backend/tests/test_payment_flow.py`.

### Load-test context

A prior local synthetic test used an isolated SQLite database and Django development server. It measured about 29 requests/second with 10 workers (p95 around 800 ms) and 15 requests/second with 25 workers (p95 around 3.9 seconds), with no observed request errors in that run. This is a local diagnostic, **not** a production capacity estimate or a substitute for load testing the deployed stack, database, cache, and payment-provider callbacks.

## 2. Configure a real payment provider (optional)

Do not enable a real provider until its merchant account, test keys, webhook, and required business/compliance checks are ready. Keep mock for local development.

### Stripe for a USD city

1. Configure the Stripe account and enable the desired payment methods in the Stripe dashboard.
2. Set `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` in the backend environment. Optionally set `STRIPE_PAYMENT_METHOD_TYPES` to a comma-separated method list; otherwise Stripe uses its account/dynamic Checkout configuration.
3. Set `FODEE_US_PAYMENT_PROVIDER=stripe` and set `FRONTEND_URL` to the customer-facing site. In production, the Stripe return URL must be HTTPS.
4. Run `python manage.py seed_initial` so the seeded Phoenix city uses the provider.
5. Register `https://<backend-host>/api/v1/payments/webhooks/stripe/` in Stripe. Subscribe to `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `checkout.session.expired`, `refund.created`, and `refund.updated`.

### Razorpay for an INR city

1. Configure the Razorpay merchant account and enable the desired cards, UPI/UPI QR, and net banking methods in its dashboard.
2. Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` in the backend environment.
3. Set `FODEE_IN_PAYMENT_PROVIDER=razorpay`, then run `python manage.py seed_initial`. Ranchi is seeded inactive; configure and verify the provider before activating the city.
4. Register `https://<backend-host>/api/v1/payments/webhooks/razorpay/` in Razorpay. Subscribe to `payment.captured`, `payment.failed`, `refund.created`, `refund.processed`, and `refund.failed`.

Never put secret keys in frontend variables or commit them. `.env.example` contains placeholders only. The backend verifies provider signatures from the raw webhook body. Live/sandbox checkout, webhook delivery, refunds, and method availability still need testing with the merchant's own test credentials.

Before accepting live payments, confirm applicable payment-aggregator/marketplace, money-transmission, consumer-protection, tax, and settlement requirements with qualified legal and payment-provider advisers.

## 3. Step-by-step local setup with WSL and Windows PostgreSQL

Commands below assume the repository is mounted in WSL at `/mnt/f/FASTAPI Projects/fodee`. Adjust the path if your checkout is elsewhere.

### Step 1: Start and configure PostgreSQL

1. Start the PostgreSQL service on Windows and make sure the `fodee` database and role exist. The role password must match the value you export below.
2. Allow connections from your WSL private network only. PostgreSQL must listen on an interface reachable from WSL, and Windows Firewall must allow that private-network connection on port `5432`; do not expose the database publicly.
3. In WSL, determine the Windows host address for your networking mode. Do not assume an old WSL IP will remain the same. Set the values Django will use:

   ```bash
   # Common for WSL2 NAT networking; confirm this is your Windows host address.
   ip route | awk '/default/ {print $3}'
   export POSTGRES_DB=fodee
   export POSTGRES_USER=fodee
   export POSTGRES_PASSWORD='<your PostgreSQL role password>'
   export POSTGRES_HOST='<Windows host address reachable from WSL>'
   export POSTGRES_PORT=5432
   ```

   Django's development settings default to PostgreSQL on `localhost:5432`. In WSL2, `localhost` may refer to WSL rather than Windows; use the reachable Windows host address when needed.

4. Confirm the database is running and reachable before migrating. If the error is `connection refused`, check the service, host, port, listener, and firewall. If PostgreSQL returns `password authentication failed`, the server was reached but the database role/password is incorrect.

The settings read process environment variables. Docker Compose reads the root `.env`, but a direct `python manage.py` run does not automatically parse that file; export the required values in the WSL shell. If `DATABASE_URL` is set, it overrides the `POSTGRES_*` variables.

### Step 2: Install and migrate the backend

```bash
cd "/mnt/f/FASTAPI Projects/fodee/backend"
python3 -m venv .venv  # Skip if you already have the intended virtual environment.
source .venv/bin/activate
python -m pip install -r requirements/dev.txt
python manage.py migrate
python manage.py createcachetable
python manage.py seed_initial
```

`requirements/base.txt` includes the Stripe and Razorpay SDKs. Use the Python version specified by the project/deployment configuration (Render is configured for Python 3.12.8).

`migrate` creates or updates application tables. `createcachetable` creates `fodee_cache`, required by the database cache and some rate limits. If a request fails with `relation "fodee_cache" does not exist`, run these commands against the same database.

Use `python manage.py makemigrations` only after changing Django models and review the generated migration before applying it with `python manage.py migrate`. `makemigrations` is a Django management command; do not run `python makemigrations`.

### Step 3: Add local demo data (optional)

```bash
python manage.py seed_demo
```

Demo data is for a private local environment. The demo accounts and shared demo password are listed in `README.md`; do not use them on a public deployment.

For a fresh local admin instead, run `python manage.py createsuperuser`, then set the user's role to `super_admin` in Django admin.

### Step 4: Start the backend

```bash
python manage.py runserver
```

Check `http://127.0.0.1:8000/api/v1/ping/`. Keep this terminal running. `manage.py` selects `config.settings.development` automatically.

### Step 5: Start the frontend

Open a second WSL terminal:

```bash
cd "/mnt/f/FASTAPI Projects/fodee/frontend"
npm install
npm run dev
```

Open `http://localhost:5173/`. Vite proxies `/api` to `http://localhost:8000`, so start the backend first. If Vite logs `ECONNREFUSED 127.0.0.1:8000`, the Django server is stopped, not listening on that address, or not yet started.

### Step 6: Verify the basic flow

1. Sign in with a local demo account or create users through the app.
2. Create/approve a restaurant and add menu items, or use seeded demo data.
3. Create and price a bill in the restaurant portal.
4. Open **Pay your bill** as a customer; scan the bill QR or enter its bill number.
5. In development, the mock payment simulator can be used to exercise success/failure without moving real money. Production forces this simulator off.
6. Confirm the payment and settlement status in the customer payment page and admin/restaurant views.

## 4. Checks to run after changing code

From the repository root or the relevant project directory:

```bash
cd backend
source .venv/bin/activate
pytest tests/test_payment_flow.py tests/test_api.py -q
python manage.py makemigrations --check --dry-run
python manage.py check --tag models
```

For the frontend:

```bash
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

These automated checks do not prove that a live provider account is enabled, that its webhook URL is reachable, or that production can sustain a given traffic level.

## 5. Common troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| PostgreSQL `connection refused` on port 5432 | PostgreSQL is stopped, listening only on Windows localhost, or blocked from WSL | Start the service; check the WSL-reachable host address, listener, port, and private firewall rule |
| `password authentication failed` | The WSL environment has a password that does not match the PostgreSQL role | Correct `POSTGRES_USER`/`POSTGRES_PASSWORD`; verify the role can connect to `POSTGRES_DB` |
| `relation "fodee_cache" does not exist` | Cache table was not created in the database currently selected by Django | Run `python manage.py migrate` and `python manage.py createcachetable` with the correct environment variables |
| Vite proxy `ECONNREFUSED 127.0.0.1:8000` | Django backend is not running on port 8000 | Start `python manage.py runserver` in the backend terminal |
| Stripe returns to `localhost` in production | `FRONTEND_URL` is unset or points at a local address | Set `FRONTEND_URL` to the deployed HTTPS frontend before enabling Stripe |
| Checkout only shows some payment methods | Provider dashboard, merchant country, account eligibility, or currency restrictions | Enable eligible methods in the merchant account and retest in sandbox |
| Owner email validation fails during restaurant onboarding | No existing account was selected as owner | Select an existing user account in the owner field |

