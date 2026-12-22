# A2Z Clicks Digital HRMS

A multi-company Django HRMS using server-rendered templates, Django ORM, PostgreSQL in production, SQLite for local development, and lightweight vanilla-JavaScript AJAX interactions.

## Main Modules

- Company onboarding and membership-based roles
- Employee, department, and designation management
- Employee 360 profile fields and secure documents
- Employee profile with verified punch in, punch out, resume, and live timer
- Attendance history with working-time and break-time totals
- Leave application and admin approval/rejection
- Payroll with server-side net salary and attendance deduction calculation
- Recruitment, performance, reports, company events, celebrations, notifications and work schedules
- Django admin configuration, production bootstrap, audit logging and `/health/`

## Local installation

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py check
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. The first visit opens company setup when no active
company exists; later visits open sign in. The setup flow creates the company,
owner account, owner employee profile, membership, default organization records,
and signs the owner in automatically. Existing users are routed by their active
company membership role rather than `is_staff`.

Create the first administrator through the environment-backed `bootstrap_admin`
command, then use Django's password-reset flow to activate employee accounts. The
optional `seed_ems` command creates demonstration records with unusable passwords;
it never publishes shared credentials.

## Environment variables

Copy `.env.example` to your server environment and set real values. This project reads configuration from environment variables directly; no extra dotenv package is required.

Important variables:

- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CSRF_TRUSTED_ORIGINS`
- `DJANGO_SECURE_SSL_REDIRECT`
- `DJANGO_DB_ENGINE`
- `DATABASE_URL` (Render PostgreSQL Internal Database URL in production)
- `DJANGO_DB_ENGINE`, `DJANGO_DB_NAME`, `DJANGO_DB_USER`, `DJANGO_DB_PASSWORD`, `DJANGO_DB_HOST`, `DJANGO_DB_PORT`
- `RENDER_EXTERNAL_HOSTNAME`
- `DJANGO_CSP_REPORT_ONLY`

SQLite is the local default. The settings are structured so the database engine/name/user/password/host/port can be supplied later for PostgreSQL without changing application code.

## Production and Render deployment

```powershell
python manage.py check
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
```

For Render:

1. Create a Render PostgreSQL database.
2. Create a Web Service connected to the GitHub repository.
3. Set build command to `bash build.sh`.
4. Set start command to `gunicorn config.wsgi:application`.
5. Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DATABASE_URL`, `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`.
6. Confirm `/health/` returns `{"status":"ok"}`.

Use HTTPS in production so secure cookies, CSRF protection, HSTS, and redirect settings work as intended.

## Security notes

- Company membership roles protect management URLs server-side; `is_staff` alone is not authorization.
- Employee attendance, leave, and payroll views are scoped to the logged-in employee.
- Attendance actions do not trust submitted employee IDs; the authenticated user relationship decides ownership.
- Profile photos are validated for extension, MIME type, and maximum size.
- Password validators and production security headers are enabled.
- Login attempts are rate-limited per IP and username.
- Employee documents are served through a permission-controlled, audit-logged download endpoint.
- No application can be guaranteed impossible to hack; dependency checks, monitoring, backups and staging remain operational responsibilities.

## Migrations, tests and backups

```powershell
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py test
```

`build.sh` runs `collectstatic`, migrations, administrator bootstrap and `check --deploy`. Review migrations and take a PostgreSQL backup before deploying. Never run `flush` or replace the production `DATABASE_URL` with SQLite.

Run `pip-audit` separately in CI when available. It is not a runtime dependency.

The default media backend uses the local filesystem. Render storage can be ephemeral, so configure private object storage or a persistent disk before relying on employee documents. Celery, Redis, WhatsApp, malware scanning and external media storage are not claimed as implemented.

## Project Structure

- `config/` Django settings, root URLs, ASGI/WSGI
- `ems/` models, forms, views, admin, URLs, tests, and seed command
- `templates/` base layout, reusable components, auth, and EMS pages
- `static/css/app.css` custom design system and responsive UI
- `static/js/` lightweight app, AJAX, and attendance scripts
- `media/` uploaded files in development
- `staticfiles/` generated by `collectstatic`
