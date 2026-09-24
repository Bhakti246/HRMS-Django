from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ems", "0003_remove_attendancesession_one_open_session_per_attendance_and_more"),
    ]

    # The multi-company migration branch owns the attendance-session
    # constraints.  Keep this compatibility migration as a no-op so a fresh
    # database does not attempt to remove the same constraint twice.
    operations = []
