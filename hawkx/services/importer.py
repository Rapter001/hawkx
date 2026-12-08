"""Bounded, allowlisted official-source importers. Publication always requires review."""
import hashlib
import json
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup
from icalendar import Calendar
import recurring_ical_events
from sqlalchemy import select
from ..extensions import db
from ..models import Content, CalendarEntry, Category, Source, SyncRun, utcnow

SCHOOL = 'https://www.hillcrestweb.com/'
NYC = 'https://www.schools.nyc.gov/calendar/2026-2027-school-year-calendar'
CALENDARS = ['505hillcrest@gmail.com', 'c_e32af78bbb6326ef4f3f78881250b2e105a3126a96a7441a5ffea244a1bd4e83@group.calendar.google.com', 'c_2f402124f5f27bd9c91bb7f65abdf2460c65acf4e1a26aaaa4e922e9b6fdbd01@group.calendar.google.com']
FEEDS = [f'https://calendar.google.com/calendar/ical/{quote(c, safe="")}/public/basic.ics' for c in CALENDARS]
ALLOWED = {SCHOOL, NYC, *FEEDS}


def setup_sources():
    entries = [('Hillcrest website', SCHOOL, 'html', 'school'), ('NYC Public Schools • verify applicability', NYC, 'nyc', 'citywide')]
    entries += [(f'Hillcrest embedded calendar {i+1}', url, 'ics', 'school') for i, url in enumerate(FEEDS)]
    for name, url, kind, scope in entries:
        if not db.session.scalar(select(Source).filter_by(url=url)):
            db.session.add(Source(name=name, url=url, kind=kind, scope=scope))


def fetch(url):
    if url not in ALLOWED:
        raise ValueError('Source URL is not allowlisted.')
    with requests.get(url, timeout=(5, 20), allow_redirects=False, stream=True,
                      headers={'User-Agent': 'HawkX/1.0 school-information-importer'}) as response:
        response.raise_for_status()
        if response.is_redirect:
            raise ValueError('Source redirected; review its new URL before importing.')
        chunks, size = [], 0
        for chunk in response.iter_content(65536):
            size += len(chunk)
            if size > 5_000_000:
                raise ValueError('Source exceeds the 5 MB import limit.')
            chunks.append(chunk)
        return b''.join(chunks)


def plain(value):
    soup = BeautifulSoup(str(value), 'html.parser')
    for tag in soup(['script', 'style', 'iframe']):
        tag.decompose()
    return soup.get_text(' ', strip=True)


def classify(title):
    title = title.lower()
    if any(t in title for t in ['recess', 'holiday', 'schools closed', 'no school', 'day off', 'winter break']):
        return 'holidays'
    if any(t in title for t in ['dismissal', 'schedule', 'remote', 'conference']):
        return 'schedule'
    if any(t in title for t in ['basketball', 'soccer', 'volleyball', 'athletic']):
        return 'sports'
    if 'spirit' in title:
        return 'spirit'
    return 'events'


def parse_ics(data, source_url, today=None):
    today = today or datetime.now(ZoneInfo('America/New_York')).date()
    calendar = Calendar.from_ical(data)
    # Expand recurring instances within a bounded, documented rolling window.
    events = recurring_ical_events.of(calendar).between(today-timedelta(days=30), today+timedelta(days=400))
    if len(events) > 2000:
        raise ValueError('Too many calendar occurrences; narrow the import window.')
    for event in events:
        if str(event.get('STATUS', '')).upper() == 'CANCELLED':
            continue
        start = event.decoded('DTSTART')
        end = event.decoded('DTEND', start)
        timed = isinstance(start, datetime)
        if timed:
            zone = ZoneInfo('America/New_York')
            start = start.replace(tzinfo=zone) if start.tzinfo is None else start.astimezone(zone)
            end = end.replace(tzinfo=zone) if isinstance(end, datetime) and end.tzinfo is None else end
            end = end.astimezone(zone) if isinstance(end, datetime) else end
            starts_on, ends_on = start.date(), end.date() if isinstance(end, datetime) else end
            label = start.strftime('%I:%M %p').lstrip('0') + ' ET'
        else:
            starts_on, ends_on = start, max(start, end-timedelta(days=1))
            label = 'All day'
        title = plain(event.get('SUMMARY', 'Untitled calendar entry'))[:240]
        uid = str(event.get('UID', ''))
        if not uid:
            raise ValueError('Calendar entry missing UID.')
        identity = uid + '|' + str(event.decoded('RECURRENCE-ID', event.decoded('DTSTART')))
        yield dict(external_id=hashlib.sha256(identity.encode()).hexdigest(), title=title,
            description=plain(event.get('DESCRIPTION', 'See the official calendar for full details.'))[:30000],
            category=classify(title), source_url=source_url, starts_on=starts_on, ends_on=max(starts_on, ends_on),
            time_label=label, location=plain(event.get('LOCATION', ''))[:240])


def parse_school(data):
    soup = BeautifulSoup(data, 'html.parser')
    seen = set()
    for slide in soup.select('.w-slide'):
        heading = slide.find(['h1', 'h2'])
        if not heading:
            continue
        title = heading.get_text(' ', strip=True)[:240]
        paragraphs = slide.find_all('p')
        description = '\n\n'.join(p.get_text(' ', strip=True) for p in paragraphs)[:30000]
        if not description or title.lower() in seen:
            continue
        seen.add(title.lower())
        link = slide.find('a', href=True)
        url = link['href'] if link and link['href'].startswith('https://') else SCHOOL
        yield dict(external_id=hashlib.sha256(title.lower().encode()).hexdigest(), title=title,
            description=description, category='announcements', source_url=url)


def parse_nyc(data):
    soup = BeautifulSoup(data, 'html.parser')
    rows = soup.select('table tr')
    count = 0
    months = {m.lower(): i for i, m in enumerate(['January','February','March','April','May','June','July','August','September','October','November','December'], 1)}
    import re
    for row in rows:
        cells = [c.get_text(' ', strip=True) for c in row.find_all('td')]
        if len(cells) < 3:
            continue
        raw, title = cells[0], cells[-1]
        matches = list(re.finditer(r'([A-Za-z]+)\s+(\d{1,2})', raw))
        if not matches:
            continue
        month_name, day = matches[0].groups()
        month = months.get(month_name.lower())
        if not month:
            continue
        start = date(2026 if month >= 7 else 2027, month, int(day))
        end = start
        if len(matches) > 1:
            m, d = matches[-1].groups()
            em = months[m.lower()]
            end = date(2026 if em >= 7 else 2027, em, int(d))
        else:
            trailing = re.search(r'\d{1,2}\s*[–—-]\s*(\d{1,2})', raw)
            if trailing:
                end = start.replace(day=int(trailing.group(1)))
        count += 1
        yield dict(external_id=hashlib.sha256((raw+'|'+title).encode()).hexdigest(), title=title[:240],
            description=title + '\n\nNYC Public Schools calendar. An administrator must verify applicability to Hillcrest before publication.',
            category=classify(title), source_url=NYC, starts_on=start, ends_on=end, time_label='All day')
    if not count:
        raise ValueError('NYC calendar table not found. Source format needs review.')


def sync_source(source):
    source_id, source_url, source_kind = source.id, source.url, source.kind
    run = SyncRun(source_id=source_id)
    db.session.add(run)
    db.session.commit()
    run_id = run.id
    try:
        data = fetch(source_url)
        parsers = {'ics': lambda d: parse_ics(d, source_url), 'html': parse_school, 'nyc': parse_nyc}
        records = list(parsers[source_kind](data))
        if source_kind == 'html' and not records:
            raise ValueError('School announcement structure changed; no items imported.')
        changed = 0
        seen_ids = set()
        for record in records:
            seen_ids.add(record['external_id'])
            digest = hashlib.sha256(json.dumps(record, sort_keys=True, default=str).encode()).hexdigest()
            category = db.session.scalar(select(Category).filter_by(slug=record['category']))
            if category is None:
                raise ValueError('Run flask setup before importing.')
            item = db.session.scalar(select(Content).filter_by(source_id=source_id, external_id=record['external_id']))
            if item and item.import_hash == digest:
                item.imported_at = utcnow()
                continue
            if not item:
                item = Content(source_id=source_id, external_id=record['external_id'])
                db.session.add(item)
            item.title, item.description = record['title'], record['description']
            item.category = category
            item.author = 'Official source import'
            item.source_url, item.imported_at, item.import_hash = record['source_url'], utcnow(), digest
            item.status, item.verified = 'review', False
            if record.get('starts_on'):
                if not item.event:
                    item.event = CalendarEntry()
                for key in ('starts_on', 'ends_on', 'time_label', 'location'):
                    setattr(item.event, key, record.get(key))
            changed += 1
        # A cancelled or removed future occurrence must not remain published.
        if source_kind == 'ics':
            today = datetime.now(ZoneInfo('America/New_York')).date()
            existing = db.session.scalars(select(Content).join(CalendarEntry).where(Content.source_id == source_id,
                CalendarEntry.starts_on >= today, CalendarEntry.starts_on < today+timedelta(days=399))).all()
            for item in existing:
                if item.external_id not in seen_ids and item.status == 'published':
                    item.status, item.verified = 'review', False
                    changed += 1
        run.count, run.status = changed, 'success'
        run.message = f'{len(records)} source records checked. New or changed information requires review.'
        run.finished_at = utcnow()
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        run = db.session.get(SyncRun, run_id)
        run.status, run.finished_at = 'failed', utcnow()
        # Never store raw response bodies, credentials, or private connection details.
        run.message = f'{type(exc).__name__}: source unavailable or invalid; check source format and connectivity.'
        db.session.commit()
    return run
