import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from ems.models import Company, CompanyMembership


class Command(BaseCommand):
    help = "Create the initial production admin from environment variables, if configured."

    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME", "").strip()
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "").strip()
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
        if not username or not password:
            self.stdout.write("Admin bootstrap skipped; credentials are not configured.")
            return

        User = get_user_model()
        user, created = User.objects.get_or_create(
            username=username,
            defaults={"email": email, "is_staff": True, "is_superuser": True},
        )
        if created:
            user.set_password(password)
            user.save(update_fields=["password"])
            self.stdout.write(self.style.SUCCESS("Initial admin account created."))
        else:
            if os.environ.get("DJANGO_SUPERUSER_RESET_PASSWORD", "").lower() in {"1", "true", "yes"}:
                user.set_password(password)
                user.is_staff = True
                user.is_superuser = True
                user.save(update_fields=["password", "is_staff", "is_superuser"])
                self.stdout.write(self.style.SUCCESS("Existing admin password was reset."))
            else:
                self.stdout.write("Admin account already exists; password was not changed.")

        # A Django superuser still needs an active company membership because
        # the application is company-scoped.  Ensure the configured bootstrap
        # account can manage the existing workspace after a redeploy.
        company = Company.objects.filter(active=True).order_by("id").first()
        if company:
            membership, _ = CompanyMembership.objects.get_or_create(
                user=user,
                company=company,
                defaults={"role": CompanyMembership.Role.OWNER, "active": True},
            )
            changed = False
            if membership.role not in {
                CompanyMembership.Role.OWNER,
                CompanyMembership.Role.HR_ADMIN,
                CompanyMembership.Role.HR_MANAGER,
            }:
                membership.role = CompanyMembership.Role.OWNER
                changed = True
            if not membership.active:
                membership.active = True
                changed = True
            if changed:
                membership.save(update_fields=["role", "active", "updated_at"])
            self.stdout.write("Admin company membership verified.")
