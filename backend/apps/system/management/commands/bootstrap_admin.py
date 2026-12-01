"""Create the first Super Admin from environment variables. Safe to run on every deploy."""
import os

from django.core.management.base import BaseCommand, CommandError

from apps.system.models import Role, User


class Command(BaseCommand):
    help = "Create a Super Admin from ADMIN_EMAIL, ADMIN_PASSWORD and ADMIN_NAME if no user with that email exists."

    def handle(self, *args, **opts):
        email, password = os.environ.get("ADMIN_EMAIL", "").strip().lower(), os.environ.get("ADMIN_PASSWORD", "")
        if not email and not password:
            self.stdout.write("ADMIN_EMAIL / ADMIN_PASSWORD not set; skipping.")
            return
        if not email or len(password) < 10:
            raise CommandError("Set ADMIN_EMAIL and an ADMIN_PASSWORD of at least 10 characters.")
        if User.objects.filter(email__iexact=email).exists():
            self.stdout.write(f"Admin {email} already exists; nothing changed.")
            return
        User.objects.create_superuser(email, password=password, full_name=os.environ.get("ADMIN_NAME", "Fodee Admin"), role=Role.SUPER_ADMIN)
        self.stdout.write(self.style.SUCCESS(f"Created Super Admin {email}."))
