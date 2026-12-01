"""Protect history from loss: these records can never be deleted (even by cascade), and the audit log can never be edited."""
from django.db.models import ProtectedError
from django.db.models.signals import pre_delete


def forbid_delete(*models):
    for model in models:
        def _block(sender, instance, **kwargs):
            raise ProtectedError(f"{sender.__name__} records are permanent history and cannot be deleted.", {instance})
        pre_delete.connect(_block, sender=model, weak=False, dispatch_uid=f"forbid_delete_{model.__name__}")


class ImmutableMixin:
    """Existing rows cannot be saved again (edited). Use for pure logs."""

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ProtectedError(f"{type(self).__name__} records cannot be edited.", {self})
        super().save(*args, **kwargs)
