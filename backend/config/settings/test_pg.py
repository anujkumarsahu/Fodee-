"""Same test settings but on PostgreSQL, so constraints, locking and concurrency behave like production.
Run: POSTGRES_HOST=... POSTGRES_PORT=... pytest --ds=config.settings.test_pg"""
from .test import *  # noqa

DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": __import__("os").environ.get("POSTGRES_DB", "fodee_test"),
                         "USER": __import__("os").environ.get("POSTGRES_USER", "fodee"), "PASSWORD": __import__("os").environ.get("POSTGRES_PASSWORD", "fodee"),
                         "HOST": __import__("os").environ.get("POSTGRES_HOST", "localhost"), "PORT": __import__("os").environ.get("POSTGRES_PORT", "5432")}}
