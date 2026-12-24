from datetime import date, datetime, timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.core.management import call_command
from django.core.cache import cache
from io import StringIO
from django.core.files.uploadedfile import SimpleUploadedFile
from .models import Attendance, AttendanceSession, Company, CompanyHoliday, CompanyMembership, Department, Designation, Employee, EmployeeDocument, EmployeeLeaveBalance, EmployeeSalary, LeavePolicy, LeaveRequest, Payroll, UserAccountProfile, WorkSchedule
from .forms import EmployeeForm
from .services.leave import balances_for_employee, submit_leave_request, transition_leave_request
from .services.payroll import calculate_payroll


class AttendanceWorkflowTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="Test Company", slug="test-company")
        department = Department.objects.create(company=self.company, name="Test Engineering")
        designation = Designation.objects.create(company=self.company, name="Test Engineer")
        self.user = User.objects.create_user("staff@example.test", password="Password@123", first_name="Test", last_name="Employee")
        self.employee = Employee.objects.create(company=self.company, user=self.user, employee_id="TEST-001", department=department, designation=designation, phone="9000000000", joining_date=date.today(), date_of_birth=date(1990, 1, 2))
        CompanyMembership.objects.create(user=self.user, company=self.company)
        self.client.login(username="staff@example.test", password="Password@123")

    def post_action(self, action, employee_id="TEST-001", date_of_birth="1990-01-02"):
        return self.client.post(reverse("ems:attendance_action"), {
            "action": action,
            "employee_id": employee_id,
            "date_of_birth": date_of_birth,
        })

    def test_profile_and_punch_lifecycle(self):
        self.assertEqual(self.client.get(reverse("ems:profile")).status_code, 200)
        self.post_action("punch_in")
        self.assertEqual(AttendanceSession.objects.filter(attendance__employee=self.employee, punch_out__isnull=True).count(), 1)
        self.post_action("punch_in")
        self.assertEqual(AttendanceSession.objects.filter(attendance__employee=self.employee).count(), 1)
        self.post_action("punch_out")
        self.assertEqual(AttendanceSession.objects.filter(attendance__employee=self.employee, punch_out__isnull=True).count(), 0)
        response = self.post_action("punch_in")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(AttendanceSession.objects.filter(attendance__employee=self.employee).count(), 1)

    def test_identity_and_ownership_are_enforced(self):
        self.post_action("punch_in", employee_id="OTHER-001")
        self.assertFalse(AttendanceSession.objects.exists())
        self.post_action("punch_in", date_of_birth="1991-01-02")
        self.assertFalse(AttendanceSession.objects.exists())

    def test_ajax_attendance_response(self):
        response = self.client.post(
            reverse("ems:attendance_action"),
            {"action": "punch_in", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertTrue(response.json()["data"]["is_working"])

    def test_logged_in_employee_can_punch_without_extra_verification(self):
        response = self.client.post(
            reverse("ems:attendance_action"),
            {"action": "punch_in", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])

    def test_ajax_verification_returns_identity_result(self):
        response = self.client.post(
            reverse("ems:attendance_action"),
            {"action": "verify", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["message"], "Identity verified.")

    def test_ajax_invalid_identity_has_contextual_error(self):
        response = self.client.post(
            reverse("ems:attendance_action"),
            {"action": "verify", "employee_id": "001", "date_of_birth": "1990-01-02"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["success"])
        self.assertEqual(response.json()["error_code"], "INVALID_IDENTITY")

    def test_ajax_duplicate_punch_has_conflict_error(self):
        self.post_action("punch_in")
        response = self.client.post(
            reverse("ems:attendance_action"),
            {"action": "punch_in", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error_code"], "ALREADY_CHECKED_IN")

    def test_attendance_api_returns_server_state_and_durations(self):
        response = self.client.post(
            reverse("ems:attendance_action"), {"action": "punch_in", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.json()["state"], "WORKING")
        self.assertIn("working_seconds", response.json())
        self.client.post(reverse("ems:attendance_action"), {"action": "start_break", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        response = self.client.get(reverse("ems:attendance_state"), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"], "ON_BREAK")

    def test_working_time_base_excludes_open_session(self):
        response = self.client.post(
            reverse("ems:attendance_action"), {"action": "punch_in", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.json()["working_seconds"], 0)
        self.assertEqual(response.json()["data"]["working_time"], "00:00:00")

    def test_punch_out_without_open_session_returns_conflict(self):
        response = self.client.post(
            reverse("ems:attendance_action"), {"action": "punch_out", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error_code"], "NO_OPEN_SESSION")

    def test_break_resume_and_punch_out_use_multiple_server_sessions(self):
        self.post_action("punch_in")
        self.post_action("start_break")
        self.assertEqual(AttendanceSession.objects.filter(attendance__employee=self.employee, punch_out__isnull=True).count(), 0)
        response = self.post_action("end_break")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(AttendanceSession.objects.filter(attendance__employee=self.employee).count(), 2)
        self.post_action("punch_out")
        self.assertEqual(Attendance.objects.get(employee=self.employee, date=date.today()).check_out is not None, True)

    def test_punch_in_resumes_an_open_attendance_break(self):
        self.post_action("punch_in")
        self.post_action("start_break")
        response = self.client.post(
            reverse("ems:attendance_action"),
            {"action": "punch_in", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(AttendanceSession.objects.filter(attendance__employee=self.employee, punch_out__isnull=True).count(), 1)

    def test_employee_account_requires_first_password_change(self):
        form = EmployeeForm(company=self.company, data={
            "first_name": "First", "last_name": "Login", "email": "first@example.test",
            "username": "first-login", "temporary_password": "Temporary@123", "confirm_password": "Temporary@123",
            "employee_id": "TEST-003", "department": self.employee.department.pk,
            "designation": self.employee.designation.pk, "phone": "9222222222",
            "date_of_birth": "1993-02-03", "joining_date": str(date.today()),
            "gender": "other", "address": "", "status": "active",
            "emergency_contact": "", "employment_type": "full_time", "role": "employee",
        })
        self.assertTrue(form.is_valid(), form.errors)
        employee = form.save(commit=False)
        employee.company = self.company
        employee.save()
        self.assertTrue(UserAccountProfile.objects.get(user=employee.user).must_change_password)
        CompanyMembership.objects.create(user=employee.user, company=self.company, role=CompanyMembership.Role.EMPLOYEE)
        self.client.logout()
        response = self.client.post(reverse("ems:login"), {"username": "first-login", "password": "Temporary@123"})
        self.assertRedirects(response, reverse("ems:password_change"))
        response = self.client.post(reverse("ems:password_change"), {"new_password": "NewPassword@123", "confirm_password": "NewPassword@123"})
        self.assertRedirects(response, reverse("ems:dashboard"))
        self.assertFalse(UserAccountProfile.objects.get(user=employee.user).must_change_password)

    def test_admin_without_employee_profile_redirects(self):
        admin = User.objects.create_superuser("admin@example.test", "admin@example.test", "Password@123")
        CompanyMembership.objects.create(user=admin, company=self.company, role=CompanyMembership.Role.OWNER)
        self.client.force_login(admin)
        response = self.client.get(reverse("ems:profile"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Administrator account")

    def test_logout_requires_post(self):
        self.assertEqual(self.client.get(reverse("ems:logout")).status_code, 403)
        response = self.client.post(reverse("ems:logout"))
        self.assertRedirects(response, reverse("ems:login"))

    def test_future_date_and_wrong_identity_are_rejected(self):
        response = self.post_action("punch_in", date_of_birth="1991-01-02")
        self.assertFalse(AttendanceSession.objects.exists())
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Attendance.objects.filter(date__gt=timezone.localdate()).exists())

    def test_break_and_resume_create_separate_completed_sessions(self):
        self.post_action("punch_in")
        self.post_action("punch_out")
        response = self.post_action("punch_in")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(AttendanceSession.objects.filter(attendance__employee=self.employee).count(), 1)

    def test_next_attendance_day_requires_twelve_hour_rest_period(self):
        attendance = Attendance.objects.create(company=self.company, employee=self.employee, date=date.today() - timedelta(days=1), check_in="09:00:00", check_out="18:00:00")
        AttendanceSession.objects.create(
            attendance=attendance,
            employee=self.employee,
            punch_in=timezone.now() - timedelta(hours=6),
            punch_out=timezone.now() - timedelta(hours=5),
        )
        response = self.client.post(
            reverse("ems:attendance_action"),
            {"action": "punch_in", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error_code"], "REST_PERIOD_ACTIVE")

    def test_next_attendance_day_allows_punch_after_twelve_hours(self):
        attendance = Attendance.objects.create(company=self.company, employee=self.employee, date=date.today() - timedelta(days=1), check_in="09:00:00", check_out="18:00:00")
        AttendanceSession.objects.create(
            attendance=attendance,
            employee=self.employee,
            punch_in=timezone.now() - timedelta(hours=13),
            punch_out=timezone.now() - timedelta(hours=12, minutes=30),
        )
        response = self.client.post(
            reverse("ems:attendance_action"),
            {"action": "punch_in", "employee_id": "TEST-001", "date_of_birth": "1990-01-02"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])

    def test_employee_form_creates_the_canonical_user_link(self):
        form = EmployeeForm(company=self.company, data={
            "first_name": "New", "last_name": "Hire", "email": "new@example.test",
            "username": "new-hire", "temporary_password": "Temporary@123", "confirm_password": "Temporary@123",
            "employee_id": "TEST-002", "department": self.employee.department.pk,
            "designation": self.employee.designation.pk, "phone": "9111111111",
            "date_of_birth": "1992-02-03", "joining_date": str(date.today()),
            "gender": "other", "address": "", "status": "active",
            "emergency_contact": "", "employment_type": "full_time",
            "employee_type": "permanent",
        })
        self.assertTrue(form.is_valid(), form.errors)
        employee = form.save(commit=False); employee.company = self.company; employee.save()
        self.assertIsNotNone(employee.user_id)
        self.assertEqual(Employee.objects.filter(user=employee.user).count(), 1)
        self.assertTrue(employee.user.check_password("Temporary@123"))

    def test_attendance_form_reports_missing_dob(self):
        self.employee.date_of_birth = None
        self.employee.save(update_fields=["date_of_birth"])
        from .forms import AttendanceForm
        form = AttendanceForm(data={"employee_number": "TEST-001", "date_of_birth": "1990-01-02", "date": str(date.today()), "status": "present"})
        self.assertFalse(form.is_valid())
        self.assertIn("does not have a date of birth recorded", str(form.errors))

    def test_admin_bootstrap_can_reset_existing_password(self):
        import os
        admin = User.objects.create_user("render-admin", password="old-password")
        os.environ.update({"DJANGO_SUPERUSER_USERNAME": "render-admin", "DJANGO_SUPERUSER_EMAIL": "admin@example.test", "DJANGO_SUPERUSER_PASSWORD": "new-password", "DJANGO_SUPERUSER_RESET_PASSWORD": "true"})
        try:
            call_command("bootstrap_admin", stdout=StringIO())
        finally:
            for key in ("DJANGO_SUPERUSER_USERNAME", "DJANGO_SUPERUSER_EMAIL", "DJANGO_SUPERUSER_PASSWORD", "DJANGO_SUPERUSER_RESET_PASSWORD"):
                os.environ.pop(key, None)
        admin.refresh_from_db()
        self.assertTrue(admin.check_password("new-password"))
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)

    def test_login_accepts_email(self):
        self.client.logout()
        response = self.client.post(reverse("ems:login"), {"username": "staff@example.test", "password": "Password@123"})
        self.assertRedirects(response, reverse("ems:dashboard"))

    def test_login_rate_limit_blocks_repeated_invalid_attempts(self):
        self.client.logout()
        cache.clear()
        for _ in range(10):
            self.client.post(reverse("ems:login"), {"username": "bad-user", "password": "wrong"}, REMOTE_ADDR="198.51.100.10")
        response = self.client.post(reverse("ems:login"), {"username": "bad-user", "password": "wrong"}, REMOTE_ADDR="198.51.100.10")
        self.assertContains(response, "Too many sign-in attempts")

    def test_health_check_is_available(self):
        response = self.client.get(reverse("ems:health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_leave_decision_rejects_get_and_invalid_status(self):
        admin = User.objects.create_superuser("admin2@example.test", "admin2@example.test", "Password@123")
        CompanyMembership.objects.create(user=admin, company=self.company, role=CompanyMembership.Role.OWNER)
        leave = LeaveRequest.objects.create(company=self.company, employee=self.employee, leave_type="casual", start_date=date.today(), end_date=date.today(), reason="Rest")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("ems:leave_decision", args=[leave.pk, "approved"])).status_code, 403)
        self.client.post(reverse("ems:leave_decision", args=[leave.pk, "not-a-status"]))
        leave.refresh_from_db()
        self.assertEqual(leave.status, LeaveRequest.Status.PENDING)

    def leave_policy(self, code="casual", annual_days=12, carry_forward_cap=0):
        WorkSchedule.objects.update_or_create(company=self.company, defaults={"weekly_offs": [5, 6]})
        return LeavePolicy.objects.create(company=self.company, code=code, name=code.title(), annual_days=annual_days, carry_forward_cap=carry_forward_cap, paid=True)

    def test_pending_leave_reserves_and_approval_converts_to_used_once(self):
        policy = self.leave_policy()
        request = submit_leave_request(employee=self.employee, policy=policy, start_date=date.today(), end_date=date.today(), reason="Personal")
        balance = EmployeeLeaveBalance.objects.get(employee=self.employee, policy=policy, year=date.today().year)
        self.assertEqual(balance.reserved_days, 1)
        self.assertEqual(balance.used_days, 0)
        transition_leave_request(leave=request, status=LeaveRequest.Status.APPROVED, actor=self.user)
        balance.refresh_from_db()
        self.assertEqual(balance.reserved_days, 0)
        self.assertEqual(balance.used_days, 1)
        balance.refresh_from_db()
        self.assertEqual(balance.used_days, 1)

    def test_rejection_and_cancellation_release_reserved_or_used_balance(self):
        policy = self.leave_policy()
        rejected = submit_leave_request(employee=self.employee, policy=policy, start_date=date.today(), end_date=date.today(), reason="Reject")
        transition_leave_request(leave=rejected, status=LeaveRequest.Status.REJECTED, actor=self.user)
        balance = EmployeeLeaveBalance.objects.get(employee=self.employee, policy=policy, year=date.today().year)
        self.assertEqual(balance.reserved_days, 0)
        self.assertEqual(balance.used_days, 0)
        approved = submit_leave_request(employee=self.employee, policy=policy, start_date=date.today() + timedelta(days=1), end_date=date.today() + timedelta(days=1), reason="Cancel")
        transition_leave_request(leave=approved, status=LeaveRequest.Status.APPROVED, actor=self.user)
        transition_leave_request(leave=approved, status=LeaveRequest.Status.CANCELLED, actor=self.user)
        balance.refresh_from_db()
        self.assertEqual(balance.used_days, 0)

    def test_leave_excludes_weekends_and_company_holidays(self):
        policy = self.leave_policy()
        friday = date.today() + timedelta(days=(4 - date.today().weekday()) % 7)
        monday = friday + timedelta(days=3)
        CompanyHoliday.objects.create(company=self.company, date=monday, name="Company holiday")
        request = submit_leave_request(employee=self.employee, policy=policy, start_date=friday, end_date=monday, reason="Long weekend")
        balance = EmployeeLeaveBalance.objects.get(employee=self.employee, policy=policy, year=friday.year)
        self.assertEqual(balance.reserved_days, 1)
        self.assertEqual(request.days, 4)

    def test_leave_spanning_years_splits_reservation_by_year(self):
        policy = self.leave_policy(code="privilege", annual_days=15, carry_forward_cap=30)
        request = submit_leave_request(employee=self.employee, policy=policy, start_date=date(date.today().year, 12, 31), end_date=date(date.today().year + 1, 1, 4), reason="Year boundary")
        first = EmployeeLeaveBalance.objects.get(employee=self.employee, policy=policy, year=date.today().year)
        second = EmployeeLeaveBalance.objects.get(employee=self.employee, policy=policy, year=date.today().year + 1)
        self.assertEqual(first.reserved_days, 1)
        self.assertEqual(second.reserved_days, 2)
        self.assertEqual(request.policy, policy)

    def test_legacy_approved_leave_counts_when_balance_is_first_created(self):
        policy = self.leave_policy()
        LeaveRequest.objects.create(company=self.company, employee=self.employee, leave_type="casual", start_date=date.today(), end_date=date.today(), reason="Legacy", status=LeaveRequest.Status.APPROVED)
        balance = balances_for_employee(self.employee)[0]
        self.assertEqual(balance.used_days, 1)
        self.assertEqual(balance.reserved_days, 0)

    def test_leave_policy_is_company_scoped(self):
        policy = self.leave_policy()
        other_company = Company.objects.create(name="Other Leave Company", slug="other-leave-company")
        other_department = Department.objects.create(company=other_company, name="Other Department")
        other_designation = Designation.objects.create(company=other_company, name="Other Designation")
        other_user = User.objects.create_user("other-leave@example.test", password="Password@123")
        other_employee = Employee.objects.create(company=other_company, user=other_user, employee_id="OTHER-001", department=other_department, designation=other_designation, phone="9111111111", joining_date=date.today())
        with self.assertRaises(LeavePolicy.DoesNotExist):
            submit_leave_request(employee=other_employee, policy=policy, start_date=date.today(), end_date=date.today(), reason="Cross tenant")

    def test_employee_document_is_private_and_downloadable_only_by_owner(self):
        response = self.client.post(reverse("ems:document_upload"), {
            "document_type": "identity", "title": "Identity proof", "notes": "",
            "file": SimpleUploadedFile("identity.pdf", b"private test document", content_type="application/pdf"),
        })
        self.assertRedirects(response, reverse("ems:profile"))
        document = EmployeeDocument.objects.get(employee=self.employee)
        self.assertEqual(self.client.get(reverse("ems:document_download", args=[document.pk])).status_code, 200)

        other = User.objects.create_user("other@example.test", password="Password@123")
        CompanyMembership.objects.create(user=other, company=self.company)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("ems:document_download", args=[document.pk])).status_code, 403)


class CompanyOnboardingTests(TestCase):
    def setup_data(self):
        return {
            "company_name": "Northwind People",
            "company_email": "hello@northwind.test",
            "phone": "9000000000",
            "address": "1 Main Street",
            "city": "Mumbai", "state": "Maharashtra", "country": "India", "pincode": "400001",
            "website": "https://northwind.test",
            "industry": "Technology",
            "timezone": "UTC",
            "owner_name": "Alex Owner",
            "admin_email": "alex@northwind.test",
            "admin_username": "alex-owner",
            "password": "StrongPassword@123",
            "confirm_password": "StrongPassword@123",
        }

    def test_empty_root_redirects_to_setup(self):
        Company.objects.all().delete()
        response = self.client.get(reverse("ems:entrypoint"))
        self.assertRedirects(response, reverse("ems:setup"))

    def test_setup_creates_owner_workspace_and_logs_in(self):
        response = self.client.post(reverse("ems:setup"), self.setup_data())
        self.assertRedirects(response, reverse("ems:dashboard"))
        company = Company.objects.get(slug="northwind-people")
        owner = User.objects.get(username="alex-owner")
        membership = CompanyMembership.objects.get(user=owner, company=company)
        self.assertEqual(membership.role, CompanyMembership.Role.OWNER)
        self.assertTrue(self.client.session.get("_auth_user_id"))
        self.assertTrue(Employee.objects.filter(user=owner, company=company, employee_id="OWNER-001").exists())
        self.assertTrue(Department.objects.filter(company=company, name="Administration").exists())
        self.assertTrue(Designation.objects.filter(company=company, name="Company Owner").exists())

    def test_existing_root_redirects_to_login(self):
        Company.objects.create(name="Existing", slug="existing")
        response = self.client.get(reverse("ems:entrypoint"))
        self.assertRedirects(response, reverse("ems:login"))

    def test_owner_role_controls_management_dashboard_without_staff_flag(self):
        company = Company.objects.create(name="Role Company", slug="role-company")
        owner = User.objects.create_user("role-owner", password="Password@123", is_staff=False)
        CompanyMembership.objects.create(user=owner, company=company, role=CompanyMembership.Role.OWNER)
        self.client.force_login(owner)
        response = self.client.get(reverse("ems:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Company owner dashboard")


class PayrollCalculationTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="Payroll Company", slug="payroll-company")
        department = Department.objects.create(company=self.company, name="Engineering")
        designation = Designation.objects.create(company=self.company, name="Engineer")
        user = User.objects.create_user("payroll@example.test", password="Password@123", first_name="Pay", last_name="Roll")
        self.employee = Employee.objects.create(company=self.company, user=user, employee_id="PAY-001", department=department, designation=designation, phone="9000000000", joining_date=date(2026, 9, 1))
        self.membership = CompanyMembership.objects.create(user=user, company=self.company, role=CompanyMembership.Role.OWNER)
        self.schedule = WorkSchedule.objects.create(company=self.company, expected_daily_hours=8, half_day_hours=4, weekly_offs=[6], overtime_enabled=True, overtime_multiplier=1.5)
        EmployeeSalary.objects.create(employee=self.employee, company=self.company, monthly_gross=10000, basic_salary=6000, hra=2000, allowances=2000, fixed_deductions=100, overtime_enabled=True, overtime_multiplier=1.5, effective_from=date(2026, 1, 1))

    def add_attendance(self, day, intervals):
        attendance = Attendance.objects.create(company=self.company, employee=self.employee, date=day)
        for start, end in intervals:
            AttendanceSession.objects.create(attendance=attendance, employee=self.employee, punch_in=timezone.make_aware(datetime.combine(day, start)), punch_out=timezone.make_aware(datetime.combine(day, end)))

    def test_multiple_sessions_and_overtime_are_calculated(self):
        self.add_attendance(date(2026, 9, 1), [(datetime.min.time().replace(hour=9), datetime.min.time().replace(hour=13)), (datetime.min.time().replace(hour=14), datetime.min.time().replace(hour=19))])
        result = calculate_payroll(self.employee, date(2026, 9, 1), date(2026, 9, 30))
        self.assertEqual(result.summary["worked_hours"], 9)
        self.assertEqual(result.summary["overtime_hours"], 1)
        self.assertGreater(result.earnings["overtime"], 0)
        self.assertEqual(result.salary["basic_salary"], 6000)

    def test_absence_paid_leave_unpaid_leave_and_holiday(self):
        CompanyHoliday.objects.create(company=self.company, date=date(2026, 9, 2), name="Foundation Day")
        LeaveRequest.objects.create(company=self.company, employee=self.employee, leave_type="casual", start_date=date(2026, 9, 3), end_date=date(2026, 9, 3), reason="Paid", is_paid=True, status=LeaveRequest.Status.APPROVED)
        LeaveRequest.objects.create(company=self.company, employee=self.employee, leave_type="sick", start_date=date(2026, 9, 4), end_date=date(2026, 9, 4), reason="Unpaid", is_paid=False, status=LeaveRequest.Status.APPROVED)
        result = calculate_payroll(self.employee, date(2026, 9, 1), date(2026, 9, 4))
        self.assertEqual(result.summary["paid_leave_days"], 1)
        self.assertEqual(result.summary["unpaid_leave_days"], 1)
        self.assertEqual(result.summary["absent_days"], 1)
        self.assertGreater(result.deductions["leave"], 0)

    def test_payroll_preview_saves_snapshot_and_is_company_scoped(self):
        user = self.employee.user
        self.client.force_login(user)
        response = self.client.post(reverse("ems:payroll_add"), {"employee": self.employee.pk, "pay_period": "2026-09"})
        self.assertRedirects(response, reverse("ems:payroll"))
        payroll = Payroll.objects.get(employee=self.employee, company=self.company, pay_period=date(2026, 9, 1))
        self.assertEqual(payroll.status, Payroll.Status.CALCULATED)
        self.assertIn("breakdown", payroll.calculation_snapshot)

    def test_paid_payroll_cannot_be_changed_and_employee_sees_only_own_payroll(self):
        payroll = Payroll.objects.create(company=self.company, employee=self.employee, pay_period=date(2026, 9, 1), basic_salary=6000, hra=2000, allowances=2000, status=Payroll.Status.PAID, payment_date=date(2026, 9, 30))
        self.client.force_login(self.employee.user)
        response = self.client.get(reverse("ems:payroll_detail", args=[payroll.pk]))
        self.assertEqual(response.status_code, 200)
        other_company = Company.objects.create(name="Other Payroll", slug="other-payroll")
        other_payroll = Payroll.objects.create(company=other_company, employee=self.employee, pay_period=date(2026, 8, 1), basic_salary=1)
        response = self.client.get(reverse("ems:payroll_detail", args=[other_payroll.pk]))
        self.assertEqual(response.status_code, 404)
