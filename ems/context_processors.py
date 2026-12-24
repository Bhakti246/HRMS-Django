from .models import Notification


def unread_notifications(request):
    company = getattr(request, "company", None)
    if not company or not request.user.is_authenticated:
        return {"unread_count": 0}
    return {"unread_count": Notification.objects.filter(company=company, recipient=request.user, read_at__isnull=True).count()}
