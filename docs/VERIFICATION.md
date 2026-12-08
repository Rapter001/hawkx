# MySQL cutover verified — December 7, 2026

The MySQL transfer is complete: 718 records matched field by field, including IDs
and timestamp microseconds. Schema consistency, search, Unicode, long URLs and
subscriber storage passed live MySQL checks. Seven public routes returned HTTP 200.
The old SQLite application file and one-time transfer code have been removed.
Older results below describe earlier development stages only.

# Current database change

The application now requires MySQL. The older SQLite/PostgreSQL notes below are historical verification records, not current deployment instructions. See `MYSQL_EMAIL_LIST.md` for the current configuration, test coverage, and remaining live-connection check.

# Verification record — December 7, 2026

## Automated application checks

- Python 3.14.7; Flask 3.1.3; local SQLite.
- Full test suite: 57 passing tests after the final invalid-date-range regression check.
- Covers existing public/admin routes, password/login/logout, real CSRF login flow, sensitive-endpoint rate limiting, untrusted Host rejection, safe production configuration, unpublished isolation, CRUD, category protection, search/pagination/date filters, XSS escaping, safe URL validation, ICS time zones/recurrence/exclusive ends, import deduplication/change review/rollback, CSV normalization/update safety, all seven directory sections, teacher/subject/weekday filters, original provenance, unconfirmed courses and historical dates.
- Six WTForms choice-tuple deprecation warnings from the existing forms remain non-failing. They do not affect the tested functionality; WTForms is pinned by the lockfile.
- `flask db check`: no pending schema changes.
- `pip check`: no broken dependencies.

## Live data checks

- All five official-source adapters completed a live fetch/import successfully.
- A repeat official sync reported zero changes across all five sources, preserving the seven locally reviewed starter records.
- Supplied CSV: 58 valid rows across seven data types; zero malformed or duplicate rows in the supplied file.
- First CSV load: 58 structured records; three existing theater calendar entries linked rather than duplicated.
- Repeat CSV load: 0 created, 0 updated, 58 unchanged.
- The supplied CSV file was not rewritten.
- No College Now or recurring club/tutoring schedule was materialized as a fabricated one-time calendar occurrence.

## Browser checks

- Desktop homepage: official purple, school crest artwork, Hillcrest High School heading and Where Every Day Counts tagline visibly rendered.
- Mobile homepage at a 390×844 viewport: no horizontal document overflow; logo, heading, search and section links readable.
- Regents Tutoring: selected Quadri + Wednesday using the actual filter controls; result reduced to one Algebra 1 record with Room 308 and its supplied times.
- College Now mobile: course cards show professor, room, supplied dates/times, original source and last-checked date; unconfirmed-year notice remains visible. No horizontal overflow.
- Existing universal search: winter-break question returned the school-linked recess entry.
- Existing calendar: correct theater dates and multi-day winter recess displayed.
- TV mode at 1280×720: document height equals viewport height; four events and footer controls fit without scrolling. Five-minute updates replace display content without leaving fullscreen. Refresh timing and offline recovery are implemented but were not observed across a full five-minute outage cycle.
- Final browser console error query: none reported.

## Remaining deployment work

- PostgreSQL, Redis server and Docker were not installed locally. PostgreSQL-specific full-text execution and Docker deployment have not been runtime-tested here. Use the supplied PostgreSQL integration script in staging before production launch.
- No hosting account/domain/HTTPS deployment was performed. Production requires those environment-specific settings.
- No administrator password was chosen for the user. Run `flask --app wsgi create-admin` to create the first account with a private password prompt.
- No GitHub changes were pushed: this workspace does not contain Git metadata or a configured remote.
- An operating-system or hosted scheduled synchronization job is documented but not silently installed. Firecrawl is an extension point, not an active connection.
