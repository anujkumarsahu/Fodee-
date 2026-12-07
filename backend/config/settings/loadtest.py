"""Load-test settings: production-like (real PostgreSQL, DB cache, PBKDF2 hashing) with only throttles raised and the mock gateway on."""
from .base import *  # noqa
DEBUG = False
ALLOWED_HOSTS = ["*"]
FODEE_ENABLE_MOCK_SIMULATOR = True
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {k: "1000000/min" for k in REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]}}  # noqa
