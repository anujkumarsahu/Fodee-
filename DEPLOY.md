# Deploy Fodee for free: Neon + Render + Netlify

```
Browser  ->  Netlify (web app)  --/api/* proxied-->  Render (Django API)  -->  Neon (PostgreSQL)
```
Why Netlify proxies `/api`: the secure login cookie only travels between the browser and the *same* site. Proxying keeps
the browser talking to one address, so login keeps working.

Free-plan facts checked on 27 Nov 2026 (plans change, re-check before relying on them):
Render free web service: 750 hours/month, sleeps after 15 minutes without traffic (about a minute to wake), no persistent disk.
Render's own free Postgres expires after 30 days, which is why the database is on Neon (1 GB, 100 compute-hours/month, sleeps after 5 minutes).
Netlify free: 300 credits/month, hard limit; proxied requests count as web requests.

## 0. Put the code on GitHub
```
cd fodee
git init && git add . && git commit -m "Fodee"
# create an empty repo on github.com, then:
git remote add origin https://github.com/<you>/fodee.git && git push -u origin main
```

## 1. Neon: database
1. Sign up at neon.com, **Create project**, name `fodee`, pick **AWS US West (Oregon)**, Postgres 16 or newer.
2. On the project page click **Connect**, choose the **direct** (not pooled) connection and copy the string:
   `postgresql://USER:PASSWORD@ep-xxxx.us-west-2.aws.neon.tech/neondb?sslmode=require`
   (Drop `&channel_binding=require` if present. A `-pooler` host also works; the app adapts.)

## 2. Render: API
1. Sign up at render.com with GitHub. **New + > Blueprint**, pick the `fodee` repo. Render reads `render.yaml`.
2. Fill the four prompts:
   - `DATABASE_URL`: the Neon string
   - `ADMIN_EMAIL`: your login email, `ADMIN_PASSWORD`: 10+ characters
   - `DJANGO_ALLOWED_HOSTS`: `fodee-api.onrender.com` (use the exact address Render shows; if the name was taken it ends differently)
3. **Apply**. The first build takes a few minutes. When the log says the service is live, open
   `https://<your-render-address>/api/v1/health/` and expect `{"status":"ok",...}`.
4. API docs are at `/api/docs/`.

## 3. Netlify: web app
1. Sign up at netlify.com with GitHub. **Add new site > Import an existing project**, pick the repo.
   Netlify reads `netlify.toml` (base `frontend`, build command, publish `dist`); leave the fields as detected.
2. **Site configuration > Environment variables > Add**: `BACKEND_URL` = `https://<your-render-address>` (no trailing slash, no /api).
3. **Deploy site**. Open the Netlify address. You should see the Fodee home page.
4. Optional: **Domain management** to rename the site (for example `fodee-demo.netlify.app`).

## 4. First login and demo data
- Log in at `/login` with `ADMIN_EMAIL` / `ADMIN_PASSWORD`. The Super Admin sees `/admin`.
- Demo restaurants, menus and discounts: in Render > fodee-api > Environment set `SEED_DEMO=true`, let it redeploy once, then set it back to `false`.
  Demo accounts share a public password, so **only do this on a private demo, and change or deactivate them in Admin > Users before sharing the link**.
- Payments run on the built-in test gateway. The simulator buttons (enabled by `FODEE_ENABLE_MOCK_SIMULATOR` and `VITE_ENABLE_SIMULATOR`) let you complete a test payment. No real money moves.

## 5. Keep it awake (optional)
Free Render sleeps after 15 minutes. Create a free monitor at uptimerobot.com: HTTP(s), URL `https://<your-render-address>/api/v1/ping/`, every 5 minutes.
`/ping/` never touches the database, so Neon can still sleep. One always-on service uses about 744 of the 750 free hours.

## 6. Updating
Push to GitHub: Render and Netlify rebuild automatically. Migrations run on each start.

## Known limits of free hosting
| Limit | Effect | Fix |
|---|---|---|
| Render sleeps | First request after idle takes about a minute and may fail once through Netlify | Uptime monitor (step 5) |
| Neon sleeps after 5 min | Adds about a second to the first query | None needed |
| Render has no persistent disk | Menu photos uploaded in the app disappear on restart | Use image links, or add object storage (Cloudinary, S3, R2) |
| No Redis / worker | Fine today: nothing uses background jobs yet | Add when needed |
| Email prints to the log | Customers get no real email | Set `EMAIL_BACKEND` to SMTP and `EMAIL_HOST*` (Brevo, Gmail app password) |
| Test payments only | No real money | Connect a live provider before launch |
| Free tiers are for demos and pilots | Not for production traffic | Move to paid plans (about the cost of a small VPS) at launch |

## Troubleshooting
- **Login works then logs out on refresh**: the site is calling Render directly. Check `BACKEND_URL` is set and the Netlify deploy log says `Wrote dist/_redirects`.
- **Deploy fails with "BACKEND_URL must be set"**: add the variable, then **Deploys > Trigger deploy**.
- **400 Bad Request from the API**: `DJANGO_ALLOWED_HOSTS` does not match the Render address.
- **Build fails on Render**: open the log; the usual cause is a wrong `DATABASE_URL`.
- **First page load is slow or shows an error once**: Render was asleep. Reload after a minute.

---

## Security & data-protection settings (added)

| Setting | Default in production | Meaning |
|---|---|---|
| `FODEE_ENABLE_API_DOCS` | `false` | `/api/docs/` and `/api/schema/` are hidden. Set `true` only while you need them. |
| `FODEE_ENABLE_DJANGO_ADMIN` | `false` | `/django-admin/` is hidden. Set `true` only when you must use it. |
| Login lock-out | always on | 5 wrong passwords lock the account for 15 minutes (recorded in the audit log). |
| Rate limits | always on | Login 10/min, register 10/hour, payments 30/min, sensitive forms 20/hour. |

**Backups:** `.github/workflows/backup.yml` dumps the database every night (kept 30 days). Add the GitHub secret `DATABASE_URL` (your Neon string). Restore with `pg_restore --clean --no-owner -d "<new url>" fodee-DATE.dump`. Neon also keeps its own point-in-time history on the free plan.

**Never lost / never duplicated:** payments, ledger, settlements, refunds, webhook events and the audit log cannot be edited or deleted; names (restaurant, branch, category, item, offer), emails, one active fee rule, one pending student check and one live payment per bill are unique in the database itself.

---

## Password reset, email confirmation, shared limits, permanent images

1. **Emails (reset + confirmation).** On Render set `FRONTEND_URL` to your Netlify address, then `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`. Brevo's free plan (300 mails/day) works. Until SMTP is set, emails only print in the Render log.
2. **Shared rate limits.** Without `REDIS_URL` the counters live in the database table `fodee_cache` (created automatically at start by `createcachetable`), so they are correct even with several servers. With `REDIS_URL` they use Redis.
3. **Permanent images.** Create a free Cloudflare R2 (or Backblaze B2 / Supabase) bucket and set `MEDIA_BUCKET_NAME`, `MEDIA_ENDPOINT_URL`, `MEDIA_ACCESS_KEY`, `MEDIA_SECRET_KEY`. Uploads then survive restarts.
4. **Links:** `/forgot-password`, `/reset-password`, `/verify-email`; change password and resend confirmation are on the Profile page. Reset links last 1 hour and work once; changing a password signs the user out everywhere.

---

## SRS controls (v1.0, Dec 2026)

Set these on Render when you go live: `FODEE_REFUND_APPROVAL_THRESHOLD` (for example `100`), `FODEE_REQUIRE_AGREEMENT=true`, optional `FODEE_BILL_TTL_HOURS` and `FODEE_MARKETING_MONTHLY_LIMIT`. Run `python manage.py migrate` (the Render start command already does).
New screens: `/pay/<token>` (secure bill link), `/receipt/<payment id>`, Admin > Finance controls, Admin > Marketing requests, Restaurant > Free marketing, onboarding "Workflow" on Admin > Food joints.


## Real payments (Stripe / Razorpay)
See `docs/SETUP_GUIDE.md`. In production the mock simulator is always off (the `FODEE_ENABLE_MOCK_SIMULATOR` variable is ignored there), so
a city left on the `mock` provider cannot confirm payments in a live deployment. Set the city's provider to `stripe` or `razorpay`, add the
keys and webhook secrets as environment variables on Render, and register the two webhook URLs in the provider dashboards.
Set `FRONTEND_URL` to your https Netlify address.

## Late or lost webhooks, load and monitoring
- **Self-healing payments.** If a provider's webhook is late, the customer's status screen asks the provider directly (at most once per 15 s per payment). For payments nobody is watching, call the reconcile job every minute: either `python manage.py reconcile_payments` (Render Cron Job) or an HTTP cron (cron-job.org, GitHub Actions) calling `POST https://<api>/api/v1/payments/reconcile/` with header `X-Cron-Secret: <FODEE_CRON_SECRET>`. It is safe to run repeatedly. Payments the provider never completes are released after 24 h (checkouts that never started after 30 min), so the bill can be paid again.
- **Provider slowness.** Calls to Stripe and Razorpay time out after 3 s to connect / 10 s to read; a failed start keeps the payment attempt, and the customer's retry reuses it.
- **Load test.** `bash scripts/load.sh` (needs PostgreSQL) runs the full pay-at-table journey through gunicorn and prints throughput and latency. Tune with `WORKERS`, `THREADS`, `USERS`, `SECONDS`. Rule of thumb: `workers = 2 x CPU cores + 1`.
