# Security, performance and deployment report

Audit date: 22 December 2026

## Implemented controls

- Authentication remains Django's password-hashed authentication with password validators and username/email login.
- Management routes use active company membership roles server-side; employee routes scope data to the authenticated user's employee profile.
- CSRF middleware remains enabled, state-changing attendance/leave/document operations use POST, and document downloads verify company plus object ownership.
- Production settings enable HTTPS redirect, secure cookies, HSTS, `HttpOnly`/`SameSite` session cookies, `X-Frame-Options`, content-type protection and same-origin referrer policy when `DJANGO_DEBUG=False`.
- Login attempts are rate-limited per IP and normalized username for one minute after ten failed attempts.
- Employee document uploads validate size and extensions; download access is authenticated, tenant-scoped and audit logged. The default media backend is still local filesystem storage and is not claimed as durable private object storage.
- Employee ID allocation is transaction-protected; attendance has unique daily records and one-open-session constraints.
- `/health/` performs a database readiness query and returns 503 when the database is unavailable.
- Optional `Content-Security-Policy-Report-Only` is available through `DJANGO_CSP_REPORT_ONLY=True`. It is report-only because a legacy print button still uses an inline handler and must be migrated before enforcement.

## Performance findings and changes

- Employee list uses `select_related` and pagination.
- Dashboard and profile queries use `select_related`/`prefetch_related` for employee, department, designation, attendance sessions and payroll relationships.
- Celebration calculation uses one employee query and performs date arithmetic in memory; it does not issue a query per employee.
- Notification lists are company/recipient scoped and indexed. Document lists are employee/company scoped and indexed.
- No Redis or Celery was added: the current deployment does not have a configured worker/Redis service, and adding them without an operational service would create false reliability. Scheduled notifications and large background reports remain future work.

No sub-two-second dashboard or sub-500ms AJAX SLA is claimed: those require production-like PostgreSQL data volume, network and Render instance measurements. The automated suite verifies correctness, not production latency.

## Verification

- `python manage.py check`: passed.
- `python manage.py check --deploy` with local defaults: emits expected warnings for missing production secret/HTTPS values.
- `python manage.py check --deploy` with production-like environment values: passed with no issues.
- `python manage.py test`: passed, 35 tests.
- `python manage.py makemigrations --check --dry-run`: no changes detected.
- `node --check static/js/app.js`: passed.
- `git diff --check`: passed apart from normal Windows LF/CRLF conversion warnings.

## Residual risks

Dependency advisories still need to be run in CI with `pip-audit`. Local media storage may be ephemeral on Render. Email/WhatsApp delivery, malware scanning, Redis/Celery scheduling, external object storage, backup drills and production monitoring require infrastructure configuration and are not represented as completed features.
