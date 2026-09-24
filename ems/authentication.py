from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class UsernameOrEmailBackend(ModelBackend):
    """Allow the login form to use either the username or account email."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or password is None:
            return None
        User = get_user_model()
        user = User.objects.filter(username__iexact=username).first()
        if user is None:
            user = User.objects.filter(email__iexact=username).first()
        if user is not None:
            # Employee uses a ForeignKey in the multi-company schema, so the
            # reverse relation is ``employees`` rather than ``employee``.
            # Staff/admin accounts may legitimately have no employee row.
            employee_qs = user.employees.all()
            if employee_qs.exists() and not employee_qs.filter(status="active").exists():
                return None
        if user and user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
