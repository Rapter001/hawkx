# Official-source research — December 7, 2026

## Hillcrest website

Source: <https://www.hillcrestweb.com/>

The official site uses Webflow HTML. Current announcements appear in slider cards (`.w-slide`) with headings, paragraphs, and source flyer links. The importer extracts plain text and the original HTTPS link. Dates embedded in prose are deliberately not guessed: an administrator may add calendar fields after reviewing the source, or use a matching structured calendar record.

The site also embeds a third-party RSS/social widget at `d2b505fl6npd9o.cloudfront.net/rss-social-widget.html?feedId=jnQ52mBqNC2TjIYV`. It is an HTML widget rather than an established school-owned RSS endpoint, so this MVP does not scrape it. Current structured school announcements are imported directly instead. Flyer PDFs remain linked; they are not automatically OCR'd or interpreted.

## Embedded calendars

The Important Dates widget declares three public Google calendar IDs and America/New_York as its time zone:

1. `505hillcrest@gmail.com`
2. `c_e32af78bbb6326ef4f3f78881250b2e105a3126a96a7441a5ffea244a1bd4e83@group.calendar.google.com`
3. `c_2f402124f5f27bd9c91bb7f65abdf2460c65acf4e1a26aaaa4e922e9b6fdbd01@group.calendar.google.com`

Each has a reachable public ICS feed at `https://calendar.google.com/calendar/ical/<percent-encoded-id>/public/basic.ics`. No API key is needed or stored. The public API key embedded in the school's widget is not used.

Live initial run: 0 occurrences from the first calendar, 219 from the second and 21 from the third. Counts vary with the rolling date window. The first calendar appears to be an older principal calendar, so it has no current-window entries; an empty valid feed is not a network failure.

Recurring instances are expanded from 30 days before synchronization through 400 days afterward. ICS date-only DTEND is exclusive and is converted to an inclusive display date. Timed entries are converted to New York time. Cancelled/removed future occurrences within the covered window return to review if previously published. Unchanged source records preserve administrator publication decisions; changed payloads require fresh review. Past archive records are retained rather than deleted.

## NYC Public Schools

Source: <https://www.schools.nyc.gov/calendar/2026-2027-school-year-calendar>

Additional official PDF: <https://www.schools.nyc.gov/docs/default-source/sections/calendar/2026-27-school-year-calendar.pdf>

The HTML page contains a structured school-year calendar table, so it is more practical and less error-prone than extracting dates from the PDF. The adapter imports 35 table records with a citywide scope. Different grade levels and school types have different dates; none are automatically published. The importer assumes July–December are in 2026 and January–June in 2027, explicitly matching this source's school year.

## Local reviewed starter content

Seven real records were published in the local database after inspecting the live sources:

- Three website updates: Almost, Maine; Saved by the Bell; Breakfast Club.
- The three Almost, Maine performances in the embedded school calendar. Dates and times were corroborated with the official homepage: December 8 and 9 at 4 PM, and December 10 at 6 PM, 2026.
- Winter recess, December 24, 2026 through January 1, 2027, from the calendar explicitly embedded by Hillcrest. The matching citywide duplicate remains in review.

These are locally reviewed source records, not an assertion of school staff approval. HAWK X is not formally affiliated with the school. All other imported records remain in the review queue. Fresh installations import everything as unpublished; no hardcoded fictional seed events are provided. The local content database is ignored by version control.

## Operational limits

- Exact duplicate suppression is within each source; human reviewers resolve overlapping sources before publishing.
- HTML announcement identity is a normalized title hash. A source title change can create a new review item. Homepage removal does not automatically erase an archived announcement.
- Feed URL changes, redirects, format changes and fetch failures are recorded as failures, without replacing existing content with empty guesses.
- Requests have connection/read timeouts and a 5 MB cap; input URLs are an exact allowlist, with redirects disabled.
- Very large or pathological recurring feeds require narrowing the adapter's window; this MVP supports the bounded official feeds, not arbitrary calendar uploads.
- No default synchronization schedule is installed; configure the CLI in the hosting platform's scheduler.
- No news, closure, holiday, or attendance answer is invented when data is absent.
