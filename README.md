# LMS — 1-to-1 Learning Management System (Phase 1)

Django + PostgreSQL + Bootstrap 5. Phase 1 contains the project foundation only:
settings, environment config, custom `User` model (ADMIN / TEACHER / PARENT),
role-based login and dashboards, the CSS architecture and the base templates.

## Setup

### 1. Create a virtual environment and install dependencies

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Create the PostgreSQL database

```bash
psql -U postgres
```

```sql
CREATE USER lms_user WITH PASSWORD 'lms_password';
CREATE DATABASE lms_db OWNER lms_user;
ALTER ROLE lms_user SET client_encoding TO 'utf8';
ALTER ROLE lms_user SET timezone TO 'UTC';
ALTER USER lms_user CREATEDB;     -- needed so `manage.py test` can create a test database
\q
```

### 3. Configure the environment

```bash
cp .env.example .env
```

Edit `.env`: set a real `DJANGO_SECRET_KEY` and make the `DB_*` values match step 2.
Generate a key with:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

### 4. Migrate and run

The custom user model must be migrated first, so generate its migration before the first `migrate`:

```bash
python manage.py makemigrations accounts
python manage.py migrate
python manage.py createsuperuser   # prompts for email, first name, password
python manage.py runserver
```

Open http://127.0.0.1:8000/ and sign in with the superuser email (ADMIN role).
Create TEACHER and PARENT users at http://127.0.0.1:8000/django-admin/ to see their portals.

### 5. Run the tests

```bash
python manage.py test
```

## Layout

```
config/            settings, root urls, wsgi/asgi
apps/<app>/        models.py, urls.py, views/, services/, tests/  (12 apps)
templates/         base.html, admin_base.html, teacher_base.html, parent_base.html,
                   layouts/dashboard_shell.html, components/, per-portal pages
static/css/        variables, global, layout, components, forms, tables, admin, teacher, parent
static/js/app.js   sidebar toggle, password toggle, confirm modal
```

The `sessions` app uses the model label `class_sessions` so it does not clash with
`django.contrib.sessions`.

Bootstrap 5 and Bootstrap Icons load from the jsDelivr CDN in `templates/base.html`.
