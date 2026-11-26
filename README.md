# Exam Duty Manager V2.0

Examination Duty Allocation System
Deen Dayal Upadhyaya College, University of Delhi.

## Technology Stack

- Python 3.14
- Django 6.0
- PostgreSQL 17
- APScheduler
- HTML, CSS and JavaScript

## Development Status

- PostgreSQL integration completed.
- V2 allocation engine implemented.
- 217 regression tests previously passed.
- Local development is isolated from production.

## Local Setup (Linux/Bash)

### 1. Clone the repository

```bash
git clone https://github.com/nakulanil/EDM-V2.git
cd EDM-V2
```

### 2. Install dependencies

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure the environment

```bash
cp .env.example .env
```

Edit .env and choose a local database password.

Generate a local Django secret key:

```bash
(umask 077; python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())" > .edm-v2-local-key)
```

### 4. Create PostgreSQL database

Install and start Docker first.

```bash
source .env

docker run -d \
    --name edm-v2-local-db \
    -e POSTGRES_USER=edm_v2 \
    -e POSTGRES_PASSWORD="$EDM_V2_DB_PASSWORD" \
    -e POSTGRES_DB=examduty_v2 \
    -p 127.0.0.1:55433:5432 \
    -v edm-v2-local-data:/var/lib/postgresql/data \
    postgres:17
```

### 5. Apply migrations

```bash
python manage.py migrate --settings=oursite.settings_v2_local
```

### 6. Create administrator account

```bash
python manage.py createsuperuser --settings=oursite.settings_v2_local
```

### 7. Import faculty records

Obtain the updated 170-faculty Excel file separately.
Complete missing fields before importing.

Dry run:

```bash
python manage.py import_teachers_excel EDM_V2_Faculty_170.xlsx \
    --output faculty_credentials.xlsx \
    --dry-run \
    --settings=oursite.settings_v2_local
```

Actual import:

```bash
python manage.py import_teachers_excel EDM_V2_Faculty_170.xlsx \
    --output faculty_credentials.xlsx \
    --settings=oursite.settings_v2_local
```

Keep the generated credentials confidential.

### 8. Start the website

```bash
SCHEDULER_ENABLED=false python manage.py runserver 127.0.0.1:8000 \
    --settings=oursite.settings_v2_local
```

Website: http://127.0.0.1:8000/

Admin panel: http://127.0.0.1:8000/admin/

### 9. Start the scheduler

In a separate terminal, activate the virtual environment and run:

```bash
python manage.py run_scheduler --settings=oursite.settings_v2_local
```

## Important

- Always use settings_v2_local for local development.
- Never connect the local setup to the production database.
- Never commit faculty data, generated credentials or secret keys.
- Local email functionality uses console output.
- Full regression tests require a separate disposable PostgreSQL test database.
- Windows users may require platform-specific setup commands.

