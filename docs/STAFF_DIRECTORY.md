# Official staff contacts

Students can open `/staff` from the homepage or footer. Names, roles, departments,
and emails are searchable there; staff contacts also appear in the main search and
the existing school contacts section. Published addresses are clickable `mailto:`
links. Names remain as written by the school, and searches accept either name order.

The source is https://www.hillcrestweb.com/staff-directory. On December 8, 2026,
the importer followed both directory pages and imported 254 unique public contacts.
One entry did not provide a valid email; its name is included with an explicit
missing-email message. No address was guessed. Repeated addresses are merged,
preserving the source's names, roles and department labels.

## Updating

Run this command from the same environment/database used by the deployed app:

```powershell
.\.venv\Scripts\python.exe -m flask --app wsgi sync-staff-directory --publish
```

For Docker: `docker compose exec web flask --app wsgi sync-staff-directory --publish`.
Use `--dry-run` to fetch/parse and report the count without saving. Omit `--publish`
to put refreshed records into staff review instead. The job is separate from page
requests; opening or searching the directory never scrapes the website. No automatic
schedule has been installed. Deploy the code to production to expose the new page;
the imported contacts already reside in the configured MySQL database.

`data/staff_contacts.json` is a public-data snapshot with the source URL and check
date. The existing school CSV remains unchanged. The database uses existing
Content/SchoolRecord tables, so no new schema migration is needed. Snapshot JSON is
for reference; refresh via the command rather than editing template records.

The fetcher allows only the official directory URL and bounded pagination, with
timeouts, response-size limits, and no redirects. It aborts on empty pages, invalid
pagination or a large unexpected decrease before overwriting contacts. Imports are
idempotent and never delete records just because a later page omits them. A missing
email for a known name preserves the previous contact with a verification warning.
Removed staff must be reviewed/unpublished through the existing staff content tools.

## Files

- `hawkx/services/staff_directory.py`: fetching, parsing, deduplication, safe import and CLI.
- `hawkx/__init__.py`: CLI registration and separation from generic source sync.
- `hawkx/admin.py`: points staff-source refresh actions to the dedicated command.
- `hawkx/routes.py`, `hawkx/templates/staff.html`: paginated staff search and contact cards.
- `hawkx/templates/home.html`, `base.html`: directory links.
- `hawkx/templates/search.html`: clickable contact addresses in main search results.
- `hawkx/services/gemini_search.py`: recognizes staff-email queries as contact searches.
- `hawkx/static/hillcrest.css`: wraps long email addresses on small screens.
- `data/staff_contacts.json`: dated official contact snapshot.
- `tests/test_staff_directory.py`: pagination, deduplication, missing emails,
  repeated imports, search, unsafe pagination and publication visibility.
