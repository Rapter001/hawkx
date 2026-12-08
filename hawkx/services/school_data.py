"""CSV ingestion and normalization. No network calls or Flask request dependencies.

Future scraping adapters can supply dictionaries to normalize_rows/import_records.
Sparse updates preserve known values; records missing from a batch are never deleted.
"""
import csv
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from sqlalchemy import select
from ..extensions import db
from ..models import Content, CalendarEntry, Category, SchoolRecord, Source, utcnow

COLUMNS = ('type','title','date_or_day','start_time','end_time','location','details','source_url','status','last_checked')
TYPES = {'event':('events','Events'), 'tutoring':('tutoring','Regents Tutoring'), 'club':('clubs','Clubs'),
         'program':('programs','After-school Programs'), 'college_course':('college-now','College Now'),
         'resource':('resources','Student Resources'), 'contact':('contacts','Contact Information')}
DAYS = ('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday')
DAY_PATTERN = r'Mon(?:day)?|Tue(?:s(?:day)?)?|Wed(?:nesday)?|Thu(?:rs(?:day)?)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?'
CSV_SOURCE = 'https://www.hillcrestweb.com/#hawkx-supplied-csv'


@dataclass
class LoadResult:
    records: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    duplicates: int = 0


def valid_web_url(value):
    try:
        parsed = urlsplit(value)
        return parsed.scheme in ('http','https') and bool(parsed.hostname) and not parsed.username and not parsed.password
    except ValueError:
        return False


def parse_day(value):
    if not value:
        return None
    for pattern in ('%Y-%m-%d', '%m/%d/%Y', '%B %d, %Y', '%b %d, %Y'):
        try:
            return datetime.strptime(value.strip(), pattern).date()
        except ValueError:
            pass
    return None


def extract_weekdays(value):
    """Only explicit weekday tokens; expand explicit ranges without inventing dates."""
    days = set()
    for match in re.finditer(rf'\b({DAY_PATTERN})\b\s*[-–—]\s*\b({DAY_PATTERN})\b', value, re.I):
        start, end = [next(i for i,d in enumerate(DAYS) if d.lower().startswith(x[:3].lower())) for x in match.groups()]
        for offset in range((end-start) % 7 + 1):
            days.add(DAYS[(start+offset) % 7])
    for match in re.finditer(rf'\b({DAY_PATTERN})\b', value, re.I):
        days.add(next(d for d in DAYS if d.lower().startswith(match.group(1)[:3].lower())))
    return [d for d in DAYS if d in days]


def clean(value):
    return str(value or '').replace('\x00','').strip()


def normalize_row(row):
    row = {key: clean(row.get(key)) for key in COLUMNS}
    kind, title = row['type'].lower(), row['title']
    if kind not in TYPES or not title:
        raise ValueError('A known type and a nonempty title are required.')
    if len(title) > 240 or len(row['details']) > 30000 or any(len(row[k]) > 2048 for k in COLUMNS if k not in ('details',)):
        raise ValueError('A field exceeds its supported length.')
    limits = {'date_or_day':240,'start_time':80,'end_time':80,'location':240,'status':120,'last_checked':80}
    if any(len(row[k]) > limit for k,limit in limits.items()):
        raise ValueError('A schedule field exceeds its supported length.')
    warnings = []
    raw_date, status = row['date_or_day'], row['status'].lower()
    starts_on, ends_on = parse_day(raw_date), None
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}/\d{4}-\d{2}-\d{2}',raw_date):
        left,right = raw_date.split('/')
        starts_on,ends_on = parse_day(left),parse_day(right)
        if not starts_on or not ends_on:
            starts_on = ends_on = None
    if starts_on:
        ends_on = ends_on or starts_on
        if ends_on < starts_on:
            warnings.append('End date precedes start date; dates are unconfirmed.')
            starts_on = ends_on = None
    weekdays = extract_weekdays(raw_date + '; ' + row['details'])
    recurring = bool(weekdays) or kind in ('tutoring','club','program','college_course')
    uncertain = any(flag in status for flag in ('unconfirmed','unspecified','verify','incomplete'))
    date_confirmed = bool(starts_on) and not uncertain and not recurring
    if raw_date and not starts_on and not extract_weekdays(raw_date):
        warnings.append('Date could not be confirmed; original value retained.')
    if uncertain:
        warnings.append('Source asks for verification. Confirm current dates, times and details with the school.')
    if kind == 'event' and not starts_on:
        warnings.append('No confirmed event date is available.')
    if not row['source_url'] or not valid_web_url(row['source_url']):
        warnings.append('Source link is missing or invalid; it is not clickable.')
    checked = parse_day(row['last_checked'])
    if not checked:
        warnings.append('Last-checked date is missing or invalid; original value retained.')
    for key in ('start_time','end_time'):
        value = row[key]
        if value and not re.fullmatch(r'(?:0?[1-9]|1[0-2]):[0-5]\d\s*[AP]M|(?:[01]?\d|2[0-3]):[0-5]\d',value,re.I):
            warnings.append(f'{key.replace("_"," ").capitalize()} is unconfirmed; see original schedule.')
    teacher_match = re.search(r'(?:teacher|professor)\s+([^;]+)',row['details'],re.I)
    teacher = teacher_match.group(1).strip().rstrip('.') if teacher_match else ''
    if not teacher:
        teacher_match = re.search(r'\b(?:Mr\.|Ms\.|Mrs\.|Dr\.)\s+[^;]+',row['details'])
        teacher = teacher_match.group(0).strip().rstrip('.') if teacher_match else ''
    subject = re.sub(r'\s+Regents tutoring$', '',title,flags=re.I) if kind == 'tutoring' else ''
    # Keep event occurrences distinct; recurring rows use explicit weekdays.
    schedule_key = ','.join(weekdays) if recurring else raw_date.casefold()
    identity = hashlib.sha256(f'{kind}|{title.casefold()}|{schedule_key}'.encode()).hexdigest()
    return dict(identity=identity,record_type=kind,title=title,date_or_day=raw_date,start_time=row['start_time'],
        end_time=row['end_time'],location=row['location'],details=row['details'],source_url=row['source_url'],
        source_status=row['status'],last_checked=row['last_checked'],checked_on=checked,starts_on=starts_on,
        ends_on=ends_on,weekdays=','.join(weekdays),subject=subject,teacher=teacher[:120],recurring=recurring,
        date_confirmed=date_confirmed,warnings='\n'.join(warnings))


def normalize_rows(rows):
    result, seen = LoadResult(), {}
    for number,row in enumerate(rows,2):
        if not any(row.values()):
            continue
        if None in row or any(isinstance(v,(list,dict)) for v in row.values()):
            result.issues.append(f'Row {number}: malformed columns; skipped.')
            continue
        try:
            record = normalize_row(row)
        except ValueError as error:
            result.issues.append(f'Row {number}: {error}')
            continue
        if record['identity'] in seen:
            result.duplicates += 1
            previous = seen[record['identity']]
            # Prefer the newest dated record. An undated duplicate cannot replace checked data.
            if (record['checked_on'] or date.min) < (previous['checked_on'] or date.min):
                continue
            merged = raw_values(previous)
            for key,value in raw_values(record).items():
                if not value or (key == 'source_url' and valid_web_url(merged[key]) and not valid_web_url(value)):
                    continue
                merged[key] = value
            record = normalize_row(merged)
        seen[record['identity']] = record
    result.records = list(seen.values())
    return result


def load_csv(path):
    path = Path(path)
    if path.stat().st_size > 5_000_000:
        raise ValueError('CSV exceeds the 5 MB size limit.')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream, strict=True)
        if not reader.fieldnames or any(k not in reader.fieldnames for k in ('type','title')):
            raise ValueError('CSV headers must include type and title.')
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError('Duplicate CSV column names are not allowed.')
        result = normalize_rows(reader)
        missing = [k for k in COLUMNS if k not in reader.fieldnames]
        if missing:
            result.issues.insert(0,'Missing optional columns treated as empty: '+', '.join(missing))
        return result


def original_row(record):
    return dict(type=record.record_type,title=record.title,date_or_day=record.date_or_day,start_time=record.start_time,
        end_time=record.end_time,location=record.location,details=record.details,source_url=record.source_url,
        status=record.source_status,last_checked=record.last_checked)


def raw_values(record):
    """Convert a normalized dictionary back to the supported input contract."""
    return dict(type=record['record_type'],title=record['title'],date_or_day=record['date_or_day'],
        start_time=record['start_time'],end_time=record['end_time'],location=record['location'],
        details=record['details'],source_url=record['source_url'],status=record['source_status'],last_checked=record['last_checked'])


def matching_event(record):
    """Link a uniquely corroborated existing event, avoiding duplicate public performances."""
    if record['record_type'] != 'event' or not record['date_confirmed']:
        return None
    candidates = db.session.scalars(select(Content).join(CalendarEntry).outerjoin(SchoolRecord).where(
        CalendarEntry.starts_on == record['starts_on'], SchoolRecord.id.is_(None))).all()
    matches = []
    def title_key(value):
        return re.sub(r'[^a-z0-9]', '',re.split(r'\s+[–—-]\s+',value)[0].lower())
    for item in candidates:
        if title_key(item.title) == title_key(record['title']) and item.event.location and re.sub(r'\W','',item.event.location.lower()) == re.sub(r'\W','',record['location'].lower()):
            matches.append(item)
    return matches[0] if len(matches)==1 else None


def import_records(result, publish=False):
    if not result.records:
        raise ValueError('No valid records. Existing data was left unchanged.')
    source = db.session.scalar(select(Source).filter_by(url=CSV_SOURCE))
    if not source:
        source = Source(name='User-provided Hillcrest CSV',url=CSV_SOURCE,kind='csv',scope='supplied')
        db.session.add(source)
        db.session.flush()
    categories = {}
    for slug,name in TYPES.values():
        category = db.session.scalar(select(Category).filter_by(slug=slug))
        if not category:
            category = Category(slug=slug,name=name)
            db.session.add(category)
            db.session.flush()
        categories[slug] = category
    counts = dict(created=0,updated=0,unchanged=0,linked=0,stale=0)
    for incoming in result.records:
        changed_existing = False
        record = db.session.scalar(select(SchoolRecord).filter_by(identity=incoming['identity']))
        if not record and not incoming['date_or_day'] and not incoming['weekdays']:
            candidates = db.session.scalars(select(SchoolRecord).where(SchoolRecord.record_type == incoming['record_type'],
                SchoolRecord.title.ilike(incoming['title'].replace('%','\\%').replace('_','\\_'), escape='\\'))).all()
            if len(candidates) == 1:
                record = candidates[0]
            elif candidates:
                result.issues.append(f'Ambiguous incomplete schedule for {incoming["title"]}; existing occurrences preserved.')
                counts['stale'] += 1
                continue
        data = dict(incoming)
        if record:
            if record.checked_on and (not data['checked_on'] or data['checked_on'] < record.checked_on):
                counts['stale'] += 1
                continue
            raw = original_row(record)
            incoming_raw = raw_values(data)
            # Fill only with useful values. Invalid replacements cannot destroy known URLs/dates.
            for key,value in incoming_raw.items():
                if not value:
                    continue
                if key == 'source_url' and not valid_web_url(value) and valid_web_url(raw[key]):
                    continue
                raw[key] = value
            data = normalize_row(raw)
            if all(getattr(record,k) == v for k,v in data.items()):
                if publish and record.content.source_id == source.id:
                    record.content.status = 'published'
                counts['unchanged'] += 1
                continue
            counts['updated'] += 1
            changed_existing = True
        else:
            content = matching_event(data)
            if content:
                counts['linked'] += 1
            else:
                content = Content(title=data['title'],description=data['details'] or 'See the supplied school record for details.',
                    category=categories[TYPES[data['record_type']][0]],source=source,external_id=data['identity'],
                    author='Hillcrest CSV',status='published' if publish else 'review')
            record = SchoolRecord(content=content)
            db.session.add(record)
            counts['created'] += 1
        for key,value in data.items():
            setattr(record,key,value)
        item = record.content
        if item.source == source:
            item.title = data['title']
            item.description = data['details'] or 'See the supplied school record for details.'
            item.source_url = data['source_url'] if valid_web_url(data['source_url']) else None
            item.imported_at = utcnow()
            if publish:
                item.status = 'published'
            elif changed_existing and item.status == 'published':
                item.status = 'review'
            if data['record_type'] == 'event' and data['date_confirmed'] and 'cancel' not in data['source_status'].lower():
                item.event = item.event or CalendarEntry()
                item.event.starts_on, item.event.ends_on = data['starts_on'],data['ends_on']
                item.event.time_label = ' – '.join(v for v in [data['start_time'],data['end_time']] if v) or 'Time not provided'
                item.event.location = data['location']
            elif item.event:
                item.event = None
        db.session.flush()
    db.session.commit()
    return counts


def display_state(record, today):
    if 'cancel' in record.source_status.lower():
        return 'cancelled'
    if record.date_confirmed and record.ends_on:
        return 'historical' if record.ends_on < today else 'upcoming'
    if record.recurring:
        return 'recurring'
    if record.record_type in ('resource','contact'):
        return 'available'
    if 'past' in record.source_status.lower():
        return 'historical'
    return 'unconfirmed'
