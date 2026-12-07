from .base import *  # noqa
from .base import env_bool  # noqa: F401

DEBUG = False

if SECRET_KEY == "insecure-dev-key-change-me-0123456789abcdef":  # noqa
    raise RuntimeError("DJANGO_SECRET_KEY must be set in production")

SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)  # noqa
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Let uptime monitors and platform health checks reach these over plain HTTP without being redirected.
SECURE_REDIRECT_EXEMPT = [r"^api/v1/ping/$", r"^api/v1/health/$"]

# Production defaults: no public API docs, no Django admin site (set FODEE_ENABLE_API_DOCS / FODEE_ENABLE_DJANGO_ADMIN=true to turn on).
FODEE_ENABLE_API_DOCS = env_bool("FODEE_ENABLE_API_DOCS", False)
FODEE_ENABLE_DJANGO_ADMIN = env_bool("FODEE_ENABLE_DJANGO_ADMIN", False)
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

# Payment safety in production: the mock simulator can never be switched on from the environment,
# and Stripe return URLs / emailed links must be HTTPS.
FODEE_ENABLE_MOCK_SIMULATOR = False
if not FRONTEND_URL.startswith("https://"):  # noqa: F405
    raise RuntimeError("FRONTEND_URL must be an https:// URL in production")
