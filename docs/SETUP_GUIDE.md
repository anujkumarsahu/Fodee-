# Fodee: payments, setup and checks

Created by Anuj Kumar.

## How payment works
- **USD cities → Stripe hosted Checkout.** Fodee creates a Checkout Session and the browser is redirected to Stripe. **INR cities → Razorpay Standard Checkout** (a hosted dialog; UPI, UPI QR, cards and net banking appear only when your Razorpay account allows them). Which provider a city uses is a field on the city (Admin → Cities); `mock` is the development default.
- Card, UPI and bank details are entered on the provider's page. Fodee never receives or stores them. The browser only gets public checkout data (Razorpay key id + order id). Secret keys stay on the server.
- **A payment becomes successful only when the provider's signed webhook arrives.** The signature is verified over the raw request body. Each event is stored once (duplicates are ignored) and the amount and currency must match the bill.
- Creating the provider order and refunds use idempotency keys. If starting checkout fails temporarily the payment attempt is kept, so retrying the same request reuses it.
- **Refunds** need an `Idempotency-Key` header and replay safely. A refund the provider has not finished stays *pending*: it reserves that part of the refundable balance, and totals and the settlement ledger change only when the provider confirms it. A failed refund releases the reservation.
- Settlement batches whose payout would be zero or negative are rejected; the adjustments stay and carry forward.
- Customers pay from a bill number, a bill QR (restaurant staff: Bills → *Show QR*) or the table QR. Totals are always calculated by the backend.

## Environment variables
| Variable | Purpose |
|---|---|
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Stripe API key and webhook signing secret |
| `STRIPE_PAYMENT_METHOD_TYPES` | Optional comma list (e.g. `card`); empty = Stripe dynamic methods |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | Razorpay credentials |
| `FODEE_US_PAYMENT_PROVIDER`, `FODEE_IN_PAYMENT_PROVIDER` | Provider a seeded city starts with (`seed_initial`; Ranchi stays inactive) |
| `FRONTEND_URL` | Must be `https://…` in production (the app refuses to start otherwise) |

A provider can be chosen for a city only when its keys are present; otherwise checkout is refused with a clear message.

### Webhooks
- Stripe → `https://<api-host>/api/v1/payments/webhooks/stripe/` with events `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `checkout.session.expired`, `refund.created`, `refund.updated`.
- Razorpay → `https://<api-host>/api/v1/payments/webhooks/razorpay/` with events `payment.captured`, `payment.failed`, `refund.created`, `refund.processed`, `refund.failed`.

The mock simulator works only in development/test and is forced off in production settings.

## Local setup (Windows + WSL + PostgreSQL)
1. In WSL: `sudo service postgresql start`, then create a database and user (`createdb fodee`).
2. `cd backend && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements/dev.txt`
3. Copy `.env.example` to `.env`; set `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST=localhost`, `POSTGRES_PORT=5432`.
4. `python manage.py migrate && python manage.py createcachetable && python manage.py seed_initial && python manage.py seed_demo`
5. `python manage.py runserver` (API on :8000). In another terminal: `cd frontend && npm install && npm run dev` (app on :5173).

| Problem | Fix |
|---|---|
| `connection refused` on 5432 | Start PostgreSQL in WSL (`sudo service postgresql start`) and check `POSTGRES_HOST/PORT` |
| `relation "fodee_cache" does not exist` | Run `python manage.py createcachetable` |
| `FRONTEND_URL must be https://` | You are running production settings; use development settings locally |
| Payment stays "pending" | The webhook has not arrived. Locally use the dev simulator (mock) or forward webhooks with the Stripe CLI / a tunnel |
| Webhook returns 400 | Wrong signing secret, or the body was altered before reaching Fodee |

## Checks after a change
```
cd backend && pytest tests/test_payment_flow.py tests/test_api.py tests/test_gateways.py
python manage.py makemigrations --check --dry-run
python manage.py check --tag models
cd ../frontend && npm run typecheck && npm run lint && npm test && npm run build
```
Note: a local SQLite load test (~29 requests/s at 10 workers) is not a production capacity estimate.
