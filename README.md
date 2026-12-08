# HAWK X

A Flask school information discovery platform for Hillcrest High School, Queens. Search spans news, announcements, events, days off, schedule changes, sports, spirit weeks, activities, and general information.

The homepage now uses Hillcrest's official purple palette and hawk/crest logo, with **Hillcrest High School — Where Every Day Counts**. The existing search, calendar, staff tools, and TV mode remain. The supplied `hillcrest_school_data.csv` is integrated into the existing SQLAlchemy database; see [docs/CSV_INTEGRATION.md](docs/CSV_INTEGRATION.md) for every changed file, the project structure, import rules, and future Firecrawl integration.

## Load or update your school CSV

No additional dependencies are required: parsing uses Python's standard `csv` module.

```powershell
.\.venv\Scripts\python.exe -m flask --app wsgi db upgrade
.\.venv\Scripts\python.exe -m flask --app wsgi import-school-data hillcrest_school_data.csv --dry-run
.\.venv\Scripts\python.exe -m flask --app wsgi import-school-data hillcrest_school_data.csv --publish
```

`--publish` makes the supplied records visible with their original uncertainty/status labels; it does not claim that the school verified the CSV. Omit `--publish` to put new and changed CSV-owned content in staff review. Replace the CSV with an updated UTF-8 file and rerun the same command. Matching rows update in place, blank fields do not clear good values, stale updates are ignored, and omitted rows are retained. Do not use a missing row as a deletion instruction; unpublish obsolete content in the staff dashboard. Restart only for code changes; data imports are visible on the next request.

The default CSV contains 58 records. Visit `/school/`, `/school/events`, `/school/tutoring`, `/school/clubs`, `/school/programs`, `/school/college-now`, `/school/resources`, and `/school/contacts`. The main search also finds teachers, subjects, clubs and resource names. The root homepage and `/dashboard` share the existing announcements and upcoming-events dashboard.

## Run locally on Windows

Python 3.14 and the project virtual environment are available. All running application features now require MySQL 8.4. The configured MySQL database contains the verified school data. The one-time transfer is complete and the old SQLite database and transfer command have been removed. See [MySQL setup](docs/MYSQL_EMAIL_LIST.md) for new installations.

```powershell
cd C:\Users\Rapter\Desktop\Code\websites\hawkx
.\.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:5000 wsgi:app
```

Open <http://127.0.0.1:5000>. Stop the server with Ctrl+C. If an instance is already running, use its existing browser tab.

For a fresh checkout:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m flask --app wsgi db upgrade
.\.venv\Scripts\python.exe -m flask --app wsgi setup
.\.venv\Scripts\python.exe -m flask --app wsgi create-admin
.\.venv\Scripts\python.exe -m flask --app wsgi sync
.\.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:5000 wsgi:app
```

`create-admin` prompts privately for your email and password (minimum 12 characters). There is no default administrator or hardcoded password. Sign in at `/admin/login`. Create content or review imports, verify the source and applicability, then publish. Unpublished records cannot be accessed through public detail pages, search, calendar, homepage, or television.

Development automatically creates a random session secret in ignored `instance/.secret`. Use `.env.example` as a reference without overwriting existing secrets. Local and production application data both use MySQL; SQLite is used only by isolated automated tests. Production also requires a strong environment secret and shared rate-limit storage.

## What is implemented

- Student email signup at `/email-list`, with consent, validation, duplicate prevention, CSRF and request limits. Staff manage subscriptions at `/admin/email-list`. Email sending is not configured.
- Responsive Hillcrest purple homepage with the official crest, category shortcuts, latest information, announcements, upcoming dates and days off.
- Search with title-weighted ranking, case-insensitive partial matching, category/date filters, snippets, and pagination. All searches run against MySQL using portable keyword matching; the former PostgreSQL stemming/index path is no longer used.
- Deterministic date interpretation for today, tomorrow, weekdays, this week, next week, and upcoming. Synonyms include break/recess. This is not a general question-answering AI. Queries about school attendance explicitly avoid interpreting missing notices as proof that school is open.
- News/announcement/activity browsing, source-linked detail pages, month/list calendar with inclusive end dates and New York times.
- Admin content creation, editing, deletion, publishing, unpublishing, category management, import review, source synchronization and counts.
- TV route at `/tv`, rotating announcements every 15 seconds, five-minute refresh, offline status, a live New York clock, pause control and creator credit. No staff controls are rendered.
- Password hashing, admin authorization, global CSRF protection, validated HTTPS links, escaped plain-text content, security headers, secure production cookies, trusted-host checking, login rate limits, bounded allowlisted source fetches and no public registration.

## Official-source integration

See [docs/SOURCES.md](docs/SOURCES.md) for source discovery, parser boundaries, verification and limitations.

Run `flask --app wsgi sync` manually, or synchronize an individual source in the staff workspace. All new or changed imports enter `review`. A source change resets its verification and replaces imported title/body/category/dates; keep editorial commentary in a separate manual entry. Unchanged imports retain their publication status and update their check timestamp. Original URLs, source identities, content hashes and synchronization history are stored. Failed imports roll back their content changes and leave a failure record.

For scheduling, configure your hosting platform's cron/job service to run the same CLI once per hour. Run only one synchronization job at a time. A Linux cron example (adapt the absolute paths):

```cron
0 * * * * cd /srv/hawkx && /srv/hawkx/.venv/bin/flask --app wsgi sync >> /var/log/hawkx-sync.log 2>&1
```

This repository does not silently enable an operating-system scheduled task. The NYC source is explicitly tied to the 2026–27 school year; update its parser/year and source URL together before the following school year. Publication of citywide dates requires school-specific verification. Duplicate suppression uses source + stable external identity, including occurrence identities for recurring events. Different sources can contain the same event: reviewers should publish the school-specific record and leave the citywide duplicate unpublished.

## Production deployment

Deploy on a Linux hosting service with Python 3.14, managed MySQL 8.4, Redis, and provider-managed HTTPS. Build using `pip install -r requirements.lock`. Run migrations as a **single release job**, not once per web worker:

```sh
flask --app wsgi db upgrade
flask --app wsgi setup
flask --app wsgi create-admin
gunicorn -c gunicorn.conf.py wsgi:app
```

Required environment:

```dotenv
APP_ENV=production
SECRET_KEY=<random value of at least 32 characters>
MYSQL_HOST=HOST
MYSQL_PORT=3306
MYSQL_DATABASE=hawkx
MYSQL_USER=USER
MYSQL_PASSWORD=PASSWORD
MYSQL_SSL_CA=/path/to/provider-ca.pem
RATELIMIT_STORAGE_URI=redis://HOST:6379/0
TRUSTED_HOSTS=your-school-domain.example
FORWARDED_ALLOW_IPS=<trusted reverse proxy IPs>
PORT=8000
```

Generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`. Store it in your host's secret manager. Separate MYSQL_* fields safely support special characters in passwords; quote values in `.env`. Use your provider's TLS database and Redis settings. The health endpoint `/health` verifies database connectivity. Secure cookies require HTTPS in production, including for local container testing. Do not enable Flask debug mode in production.

The process does not globally trust `X-Forwarded-For`. At a reverse proxy, configure trusted forwarding at the server boundary; otherwise login limits are shared by clients behind that proxy (safe but less granular). Gunicorn's `FORWARDED_ALLOW_IPS` governs trusted forwarded scheme headers. Only the reverse proxy should reach Gunicorn. Keep database/Redis on private networks. Configure platform request/body limits and log rotation.

### Docker option

`Dockerfile` runs as a non-root user. `compose.yaml` provides MySQL 8.4, Redis and a loopback-bound web process. Set `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD`, `SECRET_KEY`, and `TRUSTED_HOSTS` in `.env`. The container uses the internal `db` host; native runs use `MYSQL_HOST` from `.env`. Then:

```sh
docker compose up -d db redis
docker compose build web
docker compose run --rm web flask --app wsgi db upgrade
docker compose run --rm web flask --app wsgi setup
docker compose run --rm web flask --app wsgi create-admin
docker compose up -d web
```

Put an HTTPS reverse proxy in front of port 8000 before signing in. Run source sync with `docker compose exec web flask --app wsgi sync`. Back up MySQL daily, retain backups securely, and test restoration. Back up before schema upgrades. The local `instance/` database and its session secret are intentionally excluded from Docker and source control.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m flask --app wsgi db check
.\.venv\Scripts\python.exe -m pip check
```

Tests cover public/admin rendering, authorization, login/logout, CSRF, draft isolation, CRUD, import verification, XSS escaping, unsafe URL rejection, partial/natural search, pagination, date overlap/validation, categories, ICS recurrence and exclusive end dates, parser sanitization, idempotent synchronization, changed-source review and rollback.

To validate the MySQL path, configure a **disposable MySQL database**, run migrations, and execute `python scripts/verify_mysql.py`. It checks partial search, Unicode text, long source URLs, and subscriber persistence, rolling back its test records. The configured MySQL server has passed live schema, search, Unicode, long-URL and subscriber-storage checks. All 718 transferred records were compared field by field, including IDs and microsecond timestamps. Automated tests use isolated SQLite databases without changing live MySQL data.

Browser inspection covered desktop/mobile home, natural-language search, calendar, and TV. See [docs/VERIFICATION.md](docs/VERIFICATION.md) for the final recorded results and remaining deployment gates.

## Project layout

```text
hawkx/
  __init__.py       Application factory, configuration, CLI and security headers
  extensions.py    Flask extension initialization
  models.py        Users, categories, content, calendar, sources and sync records
  routes.py        Public blueprints
  database.py      Shared MySQL connection configuration
  newsletter.py    Signup and protected subscriber management
  admin.py         Protected publishing and import workflows
  forms.py         Validated CSRF-protected forms
  school.py        CSV CLI and filtered student-directory routes
  services/        Search, website imports and reusable CSV normalization/upsert service
  templates/       Public and staff server-rendered views
  static/          Custom CSS, JS, SVG branding
migrations/        Versioned schema, portable source uniqueness, and email subscribers
tests/             Isolated automated tests; never writes to the local content DB
scripts/           MySQL integration verification
```

Events, holidays, closures and schedule changes share a `Content` record with an optional one-to-one `CalendarEntry`. This keeps descriptions, provenance, publication status and search in one place instead of duplicating event data. Add new importer adapters only for reviewed official sources; never expose arbitrary URL fetching through an admin form.

## Local search

Search runs directly against MySQL using keyword matching, name/subject/description
search, category/date filters, and basic date phrases such as today, tomorrow and
next week. No search queries are sent to an AI provider, and no AI API key is needed.
Staff contacts remain searchable by name with clickable email addresses.

After deploying this change, rebuild/restart every web container so old workers
stop making API calls: `docker compose up -d --build web`. Remove unused API keys
from your hosting secrets as well. No database migration is required.
