# MySQL and the student email list

All application data now uses the same MySQL connection: staff accounts, content,
categories, sources, sync history, calendar events, CSV school records, and email
subscribers. No running feature falls back to SQLite or PostgreSQL. SQLite remains
only in isolated tests. The old application database and one-time transfer code have been removed.

## Configure your database

Install/provision MySQL 8.4 and create an empty database with `utf8mb4` encoding and
an application user with access to it. For example, a MySQL administrator can run:

```sql
CREATE DATABASE hawkx CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'hawkx'@'localhost' IDENTIFIED BY 'choose-a-strong-password';
GRANT ALL PRIVILEGES ON hawkx.* TO 'hawkx'@'localhost';
```

Use your hosting provider's database/user creation controls for a hosted database.
The migration account needs schema privileges; runtime privileges can be narrowed
after migrations. Match the account host to the actual application host.

Edit the existing project-root `.env`; do not overwrite its other secrets:

```dotenv
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=hawkx
MYSQL_USER=hawkx
MYSQL_PASSWORD='your-password'
MYSQL_SSL_CA=
```

For remote TLS connections set `MYSQL_SSL_CA` to your provider's CA PEM path;
certificate and hostname verification are enabled when it is supplied. Separate
fields support special characters without URL encoding. A `DATABASE_URL`, if set,
must use MySQL and takes precedence; remove an old exported shell/hosting variable
as well as any old `.env` entry. The application rejects old database URLs.

Dependencies are installed locally and pinned in `requirements.lock`. On another
machine install them with:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m flask --app wsgi db upgrade
```

## Migration completed

On December 7, 2026, all 718 legacy records were copied to the configured MySQL
database and compared field by field, including IDs, relationships, original source
URLs, and microsecond timestamps: 16 categories, 6 sources, 343 content records,
15 sync-history rows, 280 calendar entries, and 58 structured school records.
There were no staff accounts or email subscriptions in the source database.

The old `instance/hawkx.db`, one-time transfer command/module, legacy connection
setting, and PostgreSQL verification wrapper have been removed. The session secret
and school CSV remain. Normal schema migrations are retained for fresh MySQL
installs and future schema changes; they are not legacy data-transfer code.

Start the configured app:

```powershell
.\.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:5000 wsgi:app
```

For a **new empty installation only**, after configuring MySQL and running
`flask --app wsgi db upgrade`, run:

```powershell
.\.venv\Scripts\python.exe -m flask --app wsgi setup
.\.venv\Scripts\python.exe -m flask --app wsgi import-school-data hillcrest_school_data.csv --publish
.\.venv\Scripts\python.exe -m flask --app wsgi create-admin
```

Existing installations apply future schema changes with `flask --app wsgi db upgrade`.
Back up MySQL before upgrades using your database provider's backup tools.

## Signup and staff management

- The homepage callout and footer link lead to `/email-list`.
- Email addresses are trimmed and lowercased, validated, and stored once in
  `email_subscriber` with the signup timestamp and consent version. Students must
  select the consent checkbox. Signup does not create a login account.
- The form has CSRF protection and limits of 5 POSTs/minute and 20/hour per client.
  Duplicate submissions receive the same success message as new signups.
- Authorized staff can view paginated addresses at `/admin/email-list` and remove
  a subscriber with a protected POST. These responses are marked `no-store`.
  Subscriber emails never enter public school search or the search interpreter.
- This feature collects an email list. It does not verify mailbox ownership or send
  emails. No provider, scheduled mailing, or automatic welcome email is configured.
  Before adding mailing, add ownership confirmation and an unsubscribe flow.

## Docker

`compose.yaml` now provisions MySQL 8.4, Redis and the web app. Set `MYSQL_PASSWORD`
and a separate `MYSQL_ROOT_PASSWORD` in `.env` along with your production secret.
The MySQL service uses a new `mysqldata` volume; an existing PostgreSQL volume is
not deleted or reused. Native and hosted configurations use the `MYSQL_HOST` you
enter; Compose intentionally uses the internal service hostname `db`.

## Changed files

- `hawkx/database.py`: builds the single MySQL URL; rejects legacy backend URLs.
- `hawkx/__init__.py`: shared connection, pool health checks, optional TLS and route/CLI registration.
- `hawkx/models.py`: subscribers, source URL digest and MySQL-compatible long text.
- `hawkx/forms.py`, `hawkx/newsletter.py`: validation, signup persistence and staff access.
- `hawkx/templates/email_signup.html`, `admin/subscribers.html`: signup and subscriber pages.
- `hawkx/templates/home.html`, `base.html`, `admin/dashboard.html`: entry links.
- `hawkx/static/hillcrest.css`: responsive signup styling in the existing purple theme.
- `hawkx/services/search.py`: removes the PostgreSQL-only query branch; all search uses the shared database.
- `migrations/versions/19af844a0f56_initial_school_information_schema.py`: skips an oversized URL index only for new MySQL installs. The later migration replaces it with a unique digest.
- `migrations/versions/7c230a_email_list_mysql.py`: backfills URL digests, creates subscribers, expands MySQL text storage. Existing migration history is retained; its old PostgreSQL index migration is a no-op on MySQL.
- `migrations/versions/8d410b_timestamp_precision.py`: preserves microseconds in MySQL timestamps.
- `.env`, `.env.example`, `compose.yaml`: connection fields and MySQL deployment.
- `requirements.txt`, `requirements.lock`: PyMySQL, RSA authentication support and email validator; removes PostgreSQL from app requirements.
- `scripts/verify_mysql.py`: MySQL integration check with rollback. The old PostgreSQL verification wrapper was removed.
- `tests/test_newsletter_mysql.py`, `tests/test_security.py`: signup, authorization, CSRF, limits, config and schema-upgrade tests.
- `README.md`, `docs/CSV_INTEGRATION.md`, `docs/VERIFICATION.md`: updated setup and historical-verification notes.

## Verification

Automated tests cover signup, security, imports, search, and schema upgrades.
Live MySQL checks passed: schema/model consistency, keyword search, Unicode content,
long source URLs and subscriber persistence (integration test inserts rolled back).
All 718 transferred records matched field by field. Health, home, search, calendar,
student directory, signup and login returned HTTP 200 using MySQL.

For later deployments, run `python scripts/verify_mysql.py` against a disposable
MySQL database. Automated tests require no live database credentials:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
