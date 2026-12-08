# Hillcrest CSV integration and branding

## Existing project inspection

The working folder is `C:\Users\Rapter\Desktop\Code\websites\hawkx`. It contains the existing Flask app, its virtual environment, migrations, MySQL database configuration, templates, custom CSS/JS, tests and deployment configuration. It does **not** currently contain a `.git` directory or configured GitHub remote; no remote repository was changed or pushed.

Entry point: `wsgi.py`, creating the app via `hawkx.create_app`. Public routes are in `routes.py`; protected staff routes are in `admin.py`. Database configuration now comes from `MYSQL_*` fields in `.env`; both production and local application runs use MySQL. See `MYSQL_EMAIL_LIST.md` for current MySQL setup. `Content` owns searchable text and publication state; optional `CalendarEntry` owns one-time date ranges. Templates extend `base.html` and use `macros.html`; the existing frontend uses custom CSS and small vanilla-JavaScript files. This integration keeps those conventions and all existing routes.

## Data flow

1. `flask --app wsgi import-school-data [path]` opens UTF-8/BOM CSV using `csv.DictReader`. A missing path argument defaults to the root `hillcrest_school_data.csv`.
2. `load_csv` validates the header/size and feeds dictionaries to `normalize_rows`. Missing optional fields become empty values; missing titles, unsupported types, oversized fields, and malformed row widths are skipped with diagnostics. A structurally invalid CSV raises an error before database writes. Empty imports are rejected without deleting data.
3. Every original column is preserved in `SchoolRecord`, including raw `date_or_day`, `source_url`, `status` and `last_checked`. Derived fields make dates, days, subjects and teachers filterable. They never replace the original values.
4. `import_records` upserts the validated batch in one transaction. Existing SQLAlchemy `Content` records keep search and admin publication unified. Uniquely matching calendar events are linked by normalized title, date and room, preserving existing trusted text and provenance. The actual dataset linked three theater performances and created no duplicate public performances.
5. Flask requests read the database only. No request scrapes the website or reparses the CSV. Replacing the file alone does not change the database; run the import command deliberately.

The CSV is the editable input; the existing database is the serving store. `--dry-run` parses and reports without database changes. `--publish` explicitly makes supplied information public with its uncertainty labels. Without it, new/changed CSV-owned records require review. Existing linked official event records retain their own publication and content ownership.

## Update safeguards and identity

- Stable identity is type + case-normalized title + original event date or explicit recurring weekdays. A Tuesday and Wednesday meeting of the same club are separate legitimate schedule records.
- Repeated matching rows update, and repeating the entire supplied CSV makes zero changes. In-batch duplicates prefer newer checked data and retain useful nonempty values.
- Empty details, location, times, URLs and dates do not erase known values. Invalid URLs cannot replace valid stored links. Older or undated updates cannot overwrite records with a newer valid check date.
- Incomplete rows without a schedule can update a single unambiguous record of the same title/type. If multiple occurrences could match, the incomplete row is skipped instead of guessing.
- Records missing from a batch are never automatically deleted. Use staff unpublish/delete controls for intentional removal. Deleting a CSV-owned content item also deletes its structured metadata; reimporting the unchanged CSV can recreate it.
- The ten-column input has no immutable external ID. A changed title or changed event date is therefore normally a new identity. If an event is rescheduled, review/unpublish the old occurrence explicitly. A future scraper can add a stable-ID mapping through an adapter; this implementation does not invent one.
- Automatic website sync skips `kind=csv` sources. It cannot overwrite CSV-owned data. Existing linked official events may still receive official-source updates, which follow the existing review workflow.

## Accuracy and presentation

- Only explicit dates in supported formats are parsed. Dates that have passed are computed as historical at request time, using America/New_York.
- Missing, invalid, unspecified or source-marked unconfirmed dates remain unconfirmed. Raw values and warnings stay visible.
- Weekdays/ranges such as `Monday-Friday`, `Tue-Fri`, and `Mon/Wed` are normalized without generating fake event occurrences. Recurring schedules remain separate from the one-time calendar.
- The five College Now records explicitly say the year needs confirmation. Their listed dates are displayed as unconfirmed; they are excluded from upcoming calendar events.
- Tutoring subject comes from the title; teachers and professors come only from explicit `teacher`, `Professor`, or title-prefixed advisor text. Club times left blank in dedicated CSV columns remain in their original description instead of being guessed.
- Invalid external links are shown only as escaped text. Valid HTTP(S) resource/source links are clickable. Contact email/phone links use only values explicitly present in the supplied contact records.
- UI shows the source status and `last_checked`. It labels supplied CSV information separately from reviewed official imports; CSV visibility is not a claim of verification or affiliation.

## Routes and filters

| Route | Purpose |
|---|---|
| `/`, `/dashboard` | Existing dashboard, current notices, upcoming events and student-directory links |
| `/school/` | All structured school records |
| `/school/events` | One-time events, upcoming and historical |
| `/school/tutoring` | Subject, teacher and weekday filtering |
| `/school/clubs` | Clubs and weekday filtering |
| `/school/programs` | After-school activities and schedules |
| `/school/college-now` | Courses, professors, rooms and unconfirmed schedules |
| `/school/resources` | Clickable school and external student resources |
| `/school/contacts` | Address, telephone, fax and email from the CSV |
| `/search` | Existing universal search, extended to CSV titles/details/subjects/teachers/weekdays |

Directory filters include `q`, `type` (all-record view), `weekday`, `subject`, `teacher`, derived `status`, original `source_status`, and `page`. Pages contain 18 records. Derived statuses are upcoming, historical, recurring, available, unconfirmed and cancelled. “Needs verification” also matches records carrying source/data warnings. Existing content category/date filters remain unchanged.

## Future Firecrawl adapter

Keep a future scheduled scraper in a separate service or CLI worker. Have it emit dictionaries using the same ten columns, then call `normalize_rows(rows)` and `import_records(result)` inside an app context. Leave `publish=False` for automatic scraping so changes enter review. For source-owned fields, use explicit source timestamps rather than the job time when the source supplies them. An empty or incomplete scrape must not be treated as a full replacement snapshot.

Do not call Firecrawl from a route or template. Store credentials in environment variables, restrict target domains to approved official sources, and schedule a single worker through the host's job service. No Firecrawl SDK, account, secret or new dependency has been added for this future extension.

## Files added for this integration

| File | Purpose |
|---|---|
| `hawkx/services/school_data.py` | Standard-library CSV loading, row validation, conservative normalization, identity, protected upserts and derived display status |
| `hawkx/school.py` | Reusable student-directory blueprint, filters, contact links, and import CLI |
| `hawkx/templates/school/directory.html` | Shared responsive listing template for all seven data types |
| `hawkx/templates/school/record_meta.html` | Reusable original schedule, teacher, source, status, warning and last-checked display |
| `hawkx/static/hillcrest.css` | School-purple theme layered over existing CSS; directory cards and responsive refinements |
| `hawkx/static/images/hillcrest-logo.png` | Unmodified official school hawk/crest artwork downloaded from the school's published asset |
| `migrations/versions/5e9de65134c8_add_structured_school_csv_records.py` | Additive table, relationship constraints and indexes; no existing table/data deletion |
| `tests/test_school_data.py` | Real-file import, all routes, filters, data safety, deduplication, uncertainty, publication and branding tests |
| `docs/CSV_INTEGRATION.md` | This guide and complete file/change map |
| `docs/VERIFICATION.md` | Recorded test and browser results plus deployment limits |

## Existing files changed

| File | Change |
|---|---|
| `hawkx/models.py` | Added `SchoolRecord` and a one-to-one relationship on existing `Content` |
| `hawkx/__init__.py` | Registered blueprint/CLI, excluded CSV sources from network sync, fixed untrusted-host errors without trying to render URL-dependent templates |
| `hawkx/services/search.py` | Joined optional structured metadata to include teacher, subject, weekday and CSV text in the existing universal search |
| `hawkx/admin.py` | Routes CSV update requests to the CSV CLI instead of treating a CSV source as a network feed |
| `hawkx/routes.py` | Added `/dashboard` alias; retained existing public behavior |
| `hawkx/templates/base.html` | School name/tagline/logo, purple theme stylesheet, Student life navigation and school footer branding |
| `hawkx/templates/home.html` | Requested Hillcrest heading/tagline, official crest artwork, and links to all student sections |
| `hawkx/templates/macros.html` | Truthful CSV-specific provenance label |
| `hawkx/templates/detail.html` | Reused structured metadata on existing detail pages |
| `hawkx/templates/search.html` | Shows CSV status, verification need and last-checked date in universal search results |
| `hawkx/templates/sources.html` | Identifies the supplied CSV separately from directly imported official sources |
| `hawkx/templates/tv.html` | Uses Hillcrest branding and theme, preserving existing display behavior |
| `README.md` | Import/update/run commands, integration overview and documentation links |
| `.gitignore`, `.dockerignore` | Exclude the temporary official stylesheet used for brand research |

The supplied `hillcrest_school_data.csv` was **not modified**. `requirements.txt` and `requirements.lock` require no new package for this integration. Existing `app.css`, `app.js`, authentication forms, original schema migrations, website importer and deployment files were retained. Earlier baseline TV refresh improvements and security tests remain part of the application.

## Current structure

```text
hawkx/
├── hillcrest_school_data.csv
├── wsgi.py
├── requirements.txt / requirements.lock
├── README.md / .env.example
├── Dockerfile / compose.yaml / gunicorn.conf.py
├── hawkx/
│   ├── __init__.py / extensions.py / models.py / forms.py
│   ├── routes.py / admin.py / school.py
│   ├── services/
│   │   ├── search.py
│   │   ├── importer.py
│   │   └── school_data.py
│   ├── templates/
│   │   ├── base.html / home.html / macros.html
│   │   ├── search.html / detail.html / calendar.html
│   │   ├── sources.html / tv.html / error.html
│   │   ├── admin/ (existing staff views)
│   │   └── school/ (directory.html, record_meta.html)
│   └── static/
│       ├── app.css / hillcrest.css / app.js / tv.js / hawk.svg
│       └── images/hillcrest-logo.png
├── migrations/ (initial schema, full-text index, structured CSV migration)
├── tests/ (conftest, app, security, school_data)
├── docs/ (SOURCES, CSV_INTEGRATION, VERIFICATION)
├── scripts/verify_mysql.py
└── instance/ (local DB and session secret; ignored)
```

## Branding source

The official stylesheet declares primary purple `#894cb2` and pale purple `#f7eaff`. HAWK X now uses those values with white, deeper accessible purple text/buttons, and the official artwork. The main heading reads “Hillcrest High School” and the tagline reads “Where Every Day Counts.”

Source: <https://www.hillcrestweb.com/>

Logo: <https://cdn.prod.website-files.com/65dfb2f174e79e4d8a28d6cf/6aa48b8ed67f65715a6b081d_FINAL%20Every%20Day%20Counts%20PNG.png>

The logo is locally served without modification, avoiding a runtime third-party image dependency. This design does not imply school approval or claim a formal affiliation.
