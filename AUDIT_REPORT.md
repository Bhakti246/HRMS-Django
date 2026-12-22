# A2Z Clicks Digital HRMS — Existing System Audit

Audit date: 22 December 2026

## Executive summary

The project is a server-rendered Django HRMS with a single `ems` application, tenant/company scoping, role-based memberships, employee profiles, attendance sessions, leave, payroll, recruitment, performance, reports, and company settings. The application is deployable on Render and currently uses PostgreSQL when `DATABASE_URL` is configured.

The existing foundation is usable and should be upgraded incrementally. The main risks are inconsistent legacy tests, duplicated model declarations, limited separation of business logic from views/forms, incomplete employee-account integrity enforcement, and an older visual system that needs a more consistent SaaS information hierarchy.

## Current architecture

- `config/`: Django settings, root URLs, WSGI.
- `ems/`: models, forms, views, authentication backend, management commands, migrations, payroll service, and tests.
- `templates/`: server-rendered pages and reusable layout components.
- `static/`: custom CSS and vanilla JavaScript, including AJAX attendance.
- Production: Gunicorn, WhiteNoise, PostgreSQL through `DATABASE_URL`, migrations and static collection in `build.sh`.

## Functional coverage found

- Company onboarding and company membership roles.
- Username/email login and password-change flow.
- Employee, department, designation, reporting manager, employee type, emergency-contact and profile-photo fields.
- Employee profile and employee-scoped dashboard.
- Server-timestamped attendance sessions, punch in/out, breaks, resume, duplicate/open-session protection and working-time totals.
- Employee-number/date-of-birth attendance form validation.
- Leave requests and management approval/rejection.
- Payroll calculation, snapshots, status lifecycle and employee visibility restrictions.
- Recruitment, performance, reports, settings and work-schedule policy.
- Django admin registrations and production bootstrap command.

## Verified findings

### Critical/high priority

1. Resolved in this phase: the attendance regression tests were aligned with the production Employee Number + Date of Birth contract. The suite now discovers 33 tests and passes.
2. Resolved in this phase: the duplicate Python `employee_id` declaration was removed.
3. Employee ownership is represented by a `ForeignKey` with a reverse `employees` collection. The business requirement is one canonical employee profile per employee account per company; this needs explicit validation and a database constraint or a documented multi-company exception.
4. Resolved in this phase: employee ID allocation now locks the company row while allocating the next company-scoped number.

### Medium priority

5. The `ems` app contains most domain logic in a large views/forms surface. Attendance and payroll services are only partially extracted, so reusable service boundaries should be expanded without splitting the app unnecessarily.
6. Some views use compact one-line statements, which makes error handling and future review harder.
7. Several dashboard cards and navigation tools are present, but global search/notification affordances are primarily visual and are not yet a complete cross-module feature.
8. The current palette and component system are coherent but green-led rather than the requested navy/royal-blue enterprise direction. Tables, empty states, forms and mobile navigation need a unified redesign.
9. Media storage is local filesystem storage. Render filesystem storage is ephemeral unless an external object store or persistent disk is configured.

### Production configuration

10. `check --deploy` correctly warns when local defaults are used: weak development secret, DEBUG enabled, insecure cookies, missing HSTS and SSL redirect. Render must provide production environment values; these warnings are not acceptable in production.
11. `build.sh` installs dependencies, collects static files, migrates, and bootstraps an admin. The command should remain idempotent and must never delete or reset production data.
12. PostgreSQL selection is environment-driven and falls back to SQLite locally. This is appropriate, but deployment documentation must clearly require the Render PostgreSQL `DATABASE_URL`.

## Data-integrity plan

- Preserve all existing records.
- Remove only the duplicate Python field declaration; do not issue destructive schema operations for it.
- Add safe validation for one canonical active employee profile per user/company.
- Replace sequential employee-number generation with a transaction-safe company-scoped allocator or retry-on-integrity-error strategy.
- Keep existing attendance uniqueness and open-session constraints.
- Add indexes only where query patterns justify them; current company/date and employee/date indexes are useful.
- Run `makemigrations --check`, `migrate --plan`, and the complete test suite before deployment.

## UI/UX plan

1. Keep Django templates and vanilla JavaScript; do not introduce a separate frontend or DRF.
2. Establish navy/royal-blue design tokens, accessible contrast, consistent buttons/forms/tables, and responsive sidebar behavior.
3. Improve dashboard hierarchy with clear KPI cards, meaningful empty states, and actionable next steps.
4. Make every search/filter/action either functional or remove it.
5. Improve form error presentation and loading/disabled states for AJAX actions.
6. Test keyboard navigation, mobile widths, server errors, permission errors and empty databases.

## Delivery order

1. Align and expand regression tests.
2. Fix model/account integrity and safe ID allocation.
3. Improve shared layout and design system.
4. Improve module pages and empty/error states.
5. Run checks, tests and deployment smoke tests.

## Scope explicitly not claimed

Calendar integrations, biometric-device integrations, statutory compliance, Redis/Celery background processing and external document storage are not currently implemented. They should not be marketed as supported until built and tested.

## Prompt 2 implementation completed in this phase

- Added employee 360 fields for blood group, addresses, marital information, work location, probation/confirmation, experience, education, skills and certifications. Existing fields and records were preserved.
- Added `EmployeeDependent`, `EmployeeDocument`, `EmployeeMilestone`, `CompanyEvent`, `Recognition`, `Notification` and `NotificationPreference` models with tenant-scoped indexes/constraints.
- Added secure employee document upload/download routes. Templates do not expose direct file URLs; downloads are authorized against the active company and authenticated employee or management role. Upload validation limits files to 10MB and approved document extensions.
- Added profile tabs, secure document list/upload, professional/personal information, celebrations and notification navigation to the employee self-service area.
- Added a company events page and a privacy-safe upcoming celebration calculation that does not display birth years.
- Added recipient-scoped in-app notifications with deduplication support and a mark-all-read flow.
- Added a protected document-access regression test. The full suite passes after the new feature slice (`33` tests), with `python manage.py check`, `makemigrations --check --dry-run`, JavaScript syntax checking and `git diff --check` clean.

## Remaining Prompt 2 work

This phase does not claim complete support for every item in the larger prompt. Remaining work includes full employee detail/profile editing tabs for HR, dependent/milestone CRUD screens, document verification UI in the employee directory, leave-balance policy configuration, attendance correction approval workflow, recognition moderation screens, notification preferences UI, scheduled reminder delivery, email/WhatsApp channels, malware scanning, object-storage integration, and deeper performance/audit reporting. These should be delivered in separately tested increments.
