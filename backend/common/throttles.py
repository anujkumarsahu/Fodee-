from django.core.cache import caches
from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle, UserRateThrottle


class _LocalCounters:
    @property
    def cache(self):
        return caches["throttle"]


class BurstAnonThrottle(_LocalCounters, AnonRateThrottle):
    """General anonymous request rate (per IP). Counters stay in memory, not the database."""


class BurstUserThrottle(_LocalCounters, UserRateThrottle):
    """General signed-in request rate (per user). Counters stay in memory, not the database."""


class ActionScopedThrottle(SimpleRateThrottle):
    """Stricter limits for chosen viewset actions: set ``action_throttle_scopes = {"checkout": "payments"}`` on the view."""

    def __init__(self):  # the rate depends on the action, so it is looked up per request
        pass

    def allow_request(self, request, view):
        scope = (getattr(view, "action_throttle_scopes", None) or {}).get(getattr(view, "action", None))
        if not scope:
            return True
        self.scope = scope
        self.rate = self.get_rate()
        self.num_requests, self.duration = self.parse_rate(self.rate)
        return super().allow_request(request, view)

    def get_cache_key(self, request, view):
        ident = request.user.pk if request.user and request.user.is_authenticated else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}
