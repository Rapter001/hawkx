# Automatic Gemini search

The home search and `/search` automatically interpret nonempty queries with Gemini
before searching published database records. There is no AI switch or separate chat.
School directory filters remain direct database filters. Gemini produces only a
validated search plan, never school facts. It receives the query and today's New York
date, not CSV rows, accounts, or unpublished content. Result cards retain their
existing sources and verification dates.

## Free-tier setup (Windows)

1. Open https://aistudio.google.com/api-keys and create an API key for a free-tier
   project. Do **not** enable billing or attach a billing account. Check the project
   tier in AI Studio. Availability and quotas depend on your Google account/project.
2. Create `.env` in the project root if it does not exist (or edit the existing file;
   do not overwrite your other settings), and add:

   ```dotenv
   GEMINI_API_KEY=your-key-here
   GEMINI_FREE_TIER_CONFIRMED=true
   ```

   The confirmation is an operator acknowledgement that billing is disabled, not a
   Google billing check or an optional search feature. The API cannot force a billed
   project to use a free tier. Keep billing disabled to prevent charges.
3. Restart Flask/Waitress. No additional Python dependency or migration is needed:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.lock
   .\.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:5000 wsgi:app
   ```

4. Search for `Who teaches algebra tutoring on Wednesdays?`. The results banner
   displays the interpreted terms and filters without provider branding.
   If setup is incomplete, the banner explicitly says regular search is in use.

Never put the key in HTML, JavaScript, commits, or chat. `.env` is gitignored.
Docker Compose passes these same settings into the web container; recreate it after
changing `.env`.

## Behavior and limits

- Fixed model: `gemini-3.5-flash-lite`, listed with free standard text input/output
  in https://aistudio.google.com/docs/pricing (checked December 7, 2026). No paid
  model fallback, grounding tools, web search, or automatic retries are used.
- Every nonempty main search uses this interpreter when configured, including
  pagination. Identical query/date plans are cached for 15 minutes (256 entries per
  worker). Empty searches make no API calls.
- At most 5 uncached attempts per UTC minute and 100 per UTC day through the existing
  rate-limit store. Production Redis shares counters across workers. Development
  memory counters reset with the server. These are application caps, not promises
  of Google's quota. Other applications using the key also consume project quota.
- Network failures, quota exhaustion, invalid JSON, blocked/truncated replies and
  missing configuration fall back to local search with an honest status banner.
  Failed calls trigger a 60-second per-worker cooldown. Connections have a 2-second
  timeout and reads a 6-second timeout; no calls occur on each keystroke.
- Explicit date inputs override inferred dates. Recurring weekday searches match
  schedule metadata; they do not claim a particular occurrence is confirmed.
- AI interpretations can be wrong; the banner exposes applied terms and filters.
  Results always require published database records. Gemini cannot change records,
  execute SQL, fetch URLs, or publish announcements.
- Google says free-tier inputs/outputs may be used to improve its products. The
  public interface omits provider branding at the owner's request. Do not
  submit private student information. Review Google's current terms before a public
  school deployment: https://ai.google.dev/gemini-api/terms.

## Files and verification

`hawkx/services/gemini_search.py` owns the API, validation, cache, quotas and fallback.
`hawkx/services/search.py` applies validated filters to the existing SQL query.
`hawkx/routes.py` connects the interpreter to the main search. `hawkx/__init__.py`
loads server configuration and creates per-app service state. Home/results templates
display interpretation status without provider branding. `.env.example` and `compose.yaml`
document/pass configuration. `tests/test_gemini_search.py` covers mocked API behavior
and real Flask/database integration; the shared fixture prevents real API calls.

Run `.\.venv\Scripts\python.exe -m pytest -q`. Mocked tests do not verify a real
Google key, account eligibility, quota, or current model availability. After adding
your key, use the main search and confirm the Gemini status banner for a live check.
