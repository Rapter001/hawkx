# Live TV announcement banners

Staff open **Live TV announcement** in the admin navigation (`/admin/live-announcement`).
Enter up to 300 characters and choose:

- **Keep live until cleared**: the banner has no expiry.
- **At a specific date and time**: use the calendar picker and hour/minute/AM-PM dropdowns in **America/New_York**.
  The app stores UTC and displays the scheduled clearing time in New York time.
  Skipped or repeated daylight-saving times must be replaced with an unambiguous time.

Announcements are displayed in the separate header banner, not in the rotating upcoming-events lists. Use this banner for cancellations or other immediate notices. Publishing a cancellation does not automatically edit a calendar event; unpublish or update the affected event separately.

Publish replaces the current banner across all connected screens. **Clear banner
from all screens** removes it early. An expired or cleared replacement never brings
back an older message. Each action is saved in MySQL with its staff author and timestamp.
Messages are public plain text; HTML is escaped and inserted using `textContent`.

The TV polls `/tv/announcement` every five seconds with caching disabled. Polling
does not restart the update lists. Scheduled banners also expire locally when a
screen loses its connection. Indefinite banners stay visible offline; clearing or
replacing one reaches that screen when its connection returns. Delivery is therefore
best effort, not a substitute for the school's emergency alert system.

## Deploy to existing production screens

1. Deploy the changed application files to **every** web worker/container.
2. Apply the additive schema migration as one release job:
   `flask --app wsgi db upgrade`.
3. Restart/redeploy the web workers with the new code.
4. Reload each existing `/tv` screen **once**. Screens running the old JavaScript
   cannot acquire this feature solely through their old content-only refresh.
   Subsequent publish, replace, expire and clear actions need no manual screen reload.
5. Confirm `/tv/announcement` returns HTTP 200 and bypass any CDN caching for it.

For this project's Docker Compose stack, build the updated image, run
`docker compose run --rm web flask --app wsgi db upgrade`, and recreate the web
service. Use the deployment configuration connected to the existing production
database; do not accidentally create an empty replacement database.

No announcement is published as part of installation or verification.

## Implementation

- `LiveAnnouncement` model and migration `9e521c`: append-only publication/clear history.
- `LiveAnnouncementForm`: plain text, expiry mode, New York date validation.
- Staff routes and template: publish, inspect, replace and clear; admin authorization and CSRF required.
- `services/live_announcements.py`: reads the newest action and checks expiry.
- `/tv/announcement`: exposes only the active message, ID and expiry; never author/account data.
- TV template, JavaScript and CSS: full-width header banner, polling, local expiry and safe text rendering.
- `tests/test_live_announcements.py`: staff permissions, CSRF, manual/scheduled expiry,
  invalid dates, replacement, clearing, escaping and no-cache responses.
