"""Base settings shared by every environment."""
import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

PROJECT_ROOT = BASE_DIR.parent
try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv is not None:
    load_dotenv(PROJECT_ROOT / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return str(os.environ.get(name, str(default))).lower() in {"1", "true", "yes", "on"}


SECRET_KEY = env("DJANGO_SECRET_KEY", "insecure-dev-key-change-me-0123456789abcdef")
DEBUG = False
ALLOWED_HOSTS = [h for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]
if env("RENDER_EXTERNAL_HOSTNAME", ""):  # set automatically on Render
    ALLOWED_HOSTS.append(env("RENDER_EXTERNAL_HOSTNAME"))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "corsheaders",
    "drf_spectacular",
    "apps.system",
    "apps.locations",
    "apps.customers",
    "apps.restaurants",
    "apps.menus",
    "apps.discounts",
    "apps.dining",
    "apps.billing",
    "apps.payments",
    "apps.settlements",
    "apps.marketing",
    "apps.notifications",
    "apps.reviews",
    "apps.support",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "common.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

def _database_from_env():
    """DATABASE_URL (Neon, Render, Heroku style) wins; otherwise the POSTGRES_* variables are used."""
    url = env("DATABASE_URL", "")
    if not url:
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", "fodee"),
            "USER": env("POSTGRES_USER", "fodee"),
            "PASSWORD": env("POSTGRES_PASSWORD", "fodee"),
            "HOST": env("POSTGRES_HOST", "localhost"),
            "PORT": env("POSTGRES_PORT", "5432"),
        }
    from urllib.parse import parse_qs, unquote, urlparse

    u = urlparse(url)
    options = {k: v[0] for k, v in parse_qs(u.query).items() if k in {"sslmode", "connect_timeout"}}
    cfg = {"ENGINE": "django.db.backends.postgresql", "NAME": u.path.lstrip("/"), "USER": unquote(u.username or ""),
           "PASSWORD": unquote(u.password or ""), "HOST": u.hostname or "", "PORT": str(u.port or 5432), "OPTIONS": options}
    if "-pooler" in (u.hostname or ""):  # Neon's PgBouncer pooler: no server-side cursors, no persistent connections
        cfg["DISABLE_SERVER_SIDE_CURSORS"] = True
    return cfg


DATABASES = {"default": _database_from_env()}
DATABASES["default"].setdefault("CONN_MAX_AGE", int(env("DB_CONN_MAX_AGE", "60")) if "-pooler" not in (DATABASES["default"].get("HOST") or "") else 0)  # reuse connections; PgBouncer poolers manage their own
DATABASES["default"].setdefault("CONN_HEALTH_CHECKS", True)

AUTH_USER_MODEL = "system.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Store UTC, present in the city's own timezone (never hardcode a country timezone).
# Email: console in dev, SMTP via env in production (see .env.example)
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env("EMAIL_USE_TLS", "true").lower() == "true"
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "Fodee <no-reply@fodee.local>")

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
FODEE_BILL_TTL_HOURS = int(env("FODEE_BILL_TTL_HOURS", "12"))          # unpaid bill links expire (SRS section 7)
FODEE_REFUND_APPROVAL_THRESHOLD = env("FODEE_REFUND_APPROVAL_THRESHOLD", "0")  # refunds at/above this need a second approver; 0 = off
FODEE_REQUIRE_AGREEMENT = env("FODEE_REQUIRE_AGREEMENT", "false").lower() == "true"   # restaurants must accept the agreement before approval
FODEE_AGREEMENT_VERSION = env("FODEE_AGREEMENT_VERSION", "2026-12-v1")
FODEE_MARKETING_MONTHLY_LIMIT = int(env("FODEE_MARKETING_MONTHLY_LIMIT", "2"))        # free marketing: requests per restaurant per month
FRONTEND_URL = env("FRONTEND_URL", "http://localhost:5173").rstrip("/")
PASSWORD_RESET_TIMEOUT = 60 * 60  # reset links work for 1 hour

# Shared cache: rate limits must be counted across all server processes.
# Redis when REDIS_URL is set, otherwise the database (run `manage.py createcachetable`), so free hosting is covered too.
if env("REDIS_URL", ""):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": env("REDIS_URL")}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "fodee_cache"}}
# Generic request-rate counters change on EVERY request, so keeping them in the database would make every call write a row
# (and one busy account or proxy IP becomes a hot row). They live in memory per worker instead; with Redis they are shared.
# Security-critical limits (login, register, password, payments) and the login lockout stay in the shared "default" cache.
CACHES["throttle"] = CACHES["default"] if env("REDIS_URL", "") else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "fodee-throttle"}

# Permanent file storage: any S3-compatible bucket (Cloudflare R2, Backblaze B2, AWS S3, Supabase Storage).
# Without these variables files go to the server disk (temporary on free hosting).
if env("MEDIA_BUCKET_NAME", ""):
    STORAGES = {
        "default": {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": {
            "bucket_name": env("MEDIA_BUCKET_NAME"), "endpoint_url": env("MEDIA_ENDPOINT_URL", "") or None,
            "access_key": env("MEDIA_ACCESS_KEY", ""), "secret_key": env("MEDIA_SECRET_KEY", ""),
            "region_name": env("MEDIA_REGION", "auto"), "querystring_auth": True, "file_overwrite": False}},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("rest_framework_simplejwt.authentication.JWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": (
        "common.throttles.BurstAnonThrottle",
        "common.throttles.BurstUserThrottle",
        "common.throttles.ActionScopedThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {"anon": "120/min", "user": "600/min", "login": "10/min", "register": "10/hour", "payments": "30/min", "sensitive": "20/hour", "account": "10/hour"},
    "EXCEPTION_HANDLER": "common.exceptions.api_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Fodee API",
    "DESCRIPTION": "Restaurant discovery, discount and dine-in payment platform.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

CORS_ALLOWED_ORIGINS = [o for o in env("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o]
CORS_ALLOW_CREDENTIALS = True

CELERY_BROKER_URL = env("REDIS_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("REDIS_URL", "redis://localhost:6379/0")
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", False)

# ---- Fodee business configuration -------------------------------------------------
# Discount stacking policy (business decision #5, pending approval):
#   sequential   - each stackable discount applies to the remaining subtotal (spec 11.3 example)
#   highest_only - only the single best discount applies
#   additive     - stackable discounts are all computed on the original subtotal
FODEE_DISCOUNT_STACKING_POLICY = env("FODEE_DISCOUNT_STACKING_POLICY", "sequential")

# Default service charge when no rule exists (business decisions #7/#8, pending approval).
FODEE_DEFAULT_SERVICE_CHARGE_PERCENT = env("FODEE_DEFAULT_SERVICE_CHARGE_PERCENT", "10.00")
FODEE_DEFAULT_SERVICE_CHARGE_BASIS = env("FODEE_DEFAULT_SERVICE_CHARGE_BASIS", "discounted_subtotal")
# "batch": admin groups payments into payouts later. "instant": each successful payment is split at once
# (Fodee fee kept, restaurant share sent for payout in the same transaction).
FODEE_PAYOUT_MODE = env("FODEE_PAYOUT_MODE", "batch")
# Serve uploaded files from Django itself (only for small demos on hosts without a file server or object storage).
# Interactive API docs and the Django admin site expose internals: on in development, off in production unless switched on.
FODEE_ENABLE_API_DOCS = env_bool("FODEE_ENABLE_API_DOCS", True)
FODEE_ENABLE_DJANGO_ADMIN = env_bool("FODEE_ENABLE_DJANGO_ADMIN", True)
FODEE_SERVE_MEDIA = env_bool("FODEE_SERVE_MEDIA", False)

# Payment provider selection is per city; "mock" is the safe local default.
PAYMENT_WEBHOOK_SECRETS = {"mock": env("MOCK_WEBHOOK_SECRET", "mock-webhook-secret")}
# Real providers are enabled only when their keys are present. Keys come from the environment, never from code or the browser.
STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET", "")
STRIPE_PAYMENT_METHOD_TYPES = [m.strip() for m in env("STRIPE_PAYMENT_METHOD_TYPES", "").split(",") if m.strip()]  # empty = Stripe dynamic methods
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", "")
# Which provider each seeded city starts with (cities keep it as data afterwards; admins can change it per city).
FODEE_CRON_SECRET = env("FODEE_CRON_SECRET", "")  # lets a scheduler call /api/v1/payments/reconcile/ ; empty = endpoint disabled
FODEE_US_PAYMENT_PROVIDER = env("FODEE_US_PAYMENT_PROVIDER", "mock")
FODEE_IN_PAYMENT_PROVIDER = env("FODEE_IN_PAYMENT_PROVIDER", "mock")

FODEE_ALLOW_RESTAURANT_SELF_REGISTRATION = env_bool("FODEE_ALLOW_RESTAURANT_SELF_REGISTRATION", False)  # decision #14
FODEE_ENABLE_MOCK_SIMULATOR = env_bool("FODEE_ENABLE_MOCK_SIMULATOR", False)

IMAGE_UPLOAD_MAX_BYTES = 5 * 1024 * 1024
IMAGE_UPLOAD_ALLOWED_TYPES = ("image/jpeg", "image/png", "image/webp")
