from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from ..models import CompanyHoliday, Employee, EmployeeLeaveBalance, LeavePolicy, LeaveRequest, WorkSchedule


ZERO = Decimal("0.00")


def leave_days_by_year(company, start_date, end_date):
    """Count working leave days, split at the 1 January year boundary."""
    schedule = WorkSchedule.current(company)
    weekly_offs = set(schedule.weekly_offs or [6])
    holidays = set(CompanyHoliday.objects.filter(
        company=company, date__range=(start_date, end_date)
    ).values_list("date", flat=True))
    result = defaultdict(Decimal)
    cursor = start_date
    while cursor <= end_date:
        if cursor.weekday() not in weekly_offs and cursor not in holidays:
            result[cursor.year] += Decimal("1")
        cursor += timedelta(days=1)
    return dict(result)


def _request_queryset(employee, policy):
    return LeaveRequest.objects.filter(
        company=employee.company,
        employee=employee,
    ).filter(Q(policy=policy) | Q(policy__isnull=True, leave_type=policy.code))


def _request_totals(employee, policy, year):
    start = date(year, 1, 1)
    end = date(year, 12, 31)
    totals = defaultdict(Decimal)
    requests = _request_queryset(employee, policy).filter(
        start_date__lte=end, end_date__gte=start,
        status__in=[LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED],
    )
    for request in requests:
        days = leave_days_by_year(employee.company, max(request.start_date, start), min(request.end_date, end))
        amount = sum(days.values(), ZERO)
        if request.status == LeaveRequest.Status.PENDING:
            totals["reserved"] += amount
        else:
            totals["used"] += amount
    return totals


def _opening_values(employee, policy, year):
    """Calculate carry-forward without fabricating values before policy creation."""
    policy_year = policy.created_at.date().year
    if year <= policy_year:
        return Decimal(policy.annual_days), ZERO
    previous_remaining = ZERO
    for current_year in range(policy_year, year):
        previous = _request_totals(employee, policy, current_year)
        carry = min(max(previous_remaining, ZERO), Decimal(policy.carry_forward_cap))
        previous_remaining = Decimal(policy.annual_days) + carry - previous["used"] - previous["reserved"]
    carry_forward = min(max(previous_remaining, ZERO), Decimal(policy.carry_forward_cap))
    return Decimal(policy.annual_days), carry_forward


def sync_balance(employee, policy, year):
    """Idempotently rebuild reserved/used totals for one employee/year/policy."""
    balance = EmployeeLeaveBalance.objects.select_for_update().filter(
        employee=employee, company=employee.company, policy=policy, year=year
    ).first()
    if not balance:
        allocated, carried = _opening_values(employee, policy, year)
        balance = EmployeeLeaveBalance.objects.create(
            employee=employee, company=employee.company, policy=policy, year=year,
            allocated_days=allocated, carried_forward_days=carried,
        )
    totals = _request_totals(employee, policy, year)
    balance.reserved_days = totals["reserved"]
    balance.used_days = totals["used"]
    balance.save(update_fields=["reserved_days", "used_days", "updated_at"])
    return balance


def balances_for_employee(employee, year=None):
    year = year or date.today().year
    with transaction.atomic():
        policies = LeavePolicy.objects.filter(company=employee.company, active=True)
        return [sync_balance(employee, policy, year) for policy in policies]


def submit_leave_request(*, employee, policy, start_date, end_date, reason):
    """Create a pending request only when every affected year has capacity."""
    if end_date < start_date:
        raise ValidationError("End date cannot be before start date.")
    with transaction.atomic():
        employee = Employee.objects.select_for_update().get(pk=employee.pk, company=employee.company)
        policy = LeavePolicy.objects.select_for_update().get(pk=policy.pk, company=employee.company, active=True)
        if LeaveRequest.objects.filter(
            company=employee.company, employee=employee,
            status__in=[LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED],
            start_date__lte=end_date, end_date__gte=start_date,
        ).exists():
            raise ValidationError("This leave overlaps an existing request.")
        requested = leave_days_by_year(employee.company, start_date, end_date)
        if not requested:
            raise ValidationError("The selected dates contain no working leave days.")
        for year, days in requested.items():
            balance = sync_balance(employee, policy, year)
            if days > balance.available_days:
                raise ValidationError(
                    f"Insufficient {policy.name} balance for {year}. Available: {balance.available_days} days."
                )
        request = LeaveRequest.objects.create(
            employee=employee, company=employee.company, policy=policy,
            leave_type=policy.code, start_date=start_date, end_date=end_date,
            reason=reason, is_paid=policy.paid, status=LeaveRequest.Status.PENDING,
        )
        for year in requested:
            sync_balance(employee, policy, year)
        return request


def transition_leave_request(*, leave, status, actor=None, remarks=""):
    """Change status and rebuild balances exactly once inside one transaction."""
    allowed = {LeaveRequest.Status.APPROVED, LeaveRequest.Status.REJECTED, LeaveRequest.Status.CANCELLED}
    if status not in allowed:
        raise ValidationError("Invalid leave status.")
    with transaction.atomic():
        leave = LeaveRequest.objects.select_for_update().select_related("employee", "policy").get(pk=leave.pk)
        if leave.status not in {LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED}:
            raise ValidationError("This leave request can no longer be changed.")
        if status == LeaveRequest.Status.CANCELLED and leave.status not in {LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED}:
            raise ValidationError("Only pending or approved leave can be cancelled.")
        leave.status = status
        leave.remarks = remarks or leave.remarks
        if status == LeaveRequest.Status.APPROVED:
            leave.approved_by = actor
            leave.approved_at = __import__("django.utils.timezone", fromlist=["now"]).now()
        elif status == LeaveRequest.Status.REJECTED:
            leave.rejected_by = actor
            leave.rejected_at = __import__("django.utils.timezone", fromlist=["now"]).now()
        leave.save(update_fields=["status", "remarks", "approved_by", "approved_at", "rejected_by", "rejected_at", "updated_at"])
        policy = leave.policy or LeavePolicy.objects.filter(company=leave.company, code=leave.leave_type, active=True).first()
        if policy:
            for year in leave_days_by_year(leave.company, leave.start_date, leave.end_date):
                sync_balance(leave.employee, policy, year)
        return leave
