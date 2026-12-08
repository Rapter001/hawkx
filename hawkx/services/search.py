import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import select, or_, and_, case
from ..models import Content, Category, CalendarEntry, SchoolRecord

STOP = set('when is are there any the a an on in at for of to whats what happening school upcoming next this does do have we i it'.split())


def interpret(query, today=None):
    today = today or datetime.now(ZoneInfo('America/New_York')).date()
    normalized = query.lower().replace("'", '')
    start = end = None
    if 'next week' in normalized:
        start = today + timedelta(days=7-today.weekday())
        end = start + timedelta(days=6)
    elif 'this week' in normalized:
        start, end = today, today + timedelta(days=6-today.weekday())
    elif 'tomorrow' in normalized:
        start = end = today + timedelta(days=1)
    elif 'today' in normalized:
        start = end = today
    else:
        for i, day in enumerate(['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']):
            if day in normalized:
                start = end = today + timedelta(days=(i-today.weekday()) % 7 or (7 if 'next' in normalized else 0))
                break
    if 'upcoming' in normalized and not start:
        start = today
    ignored = STOP | set('week today tomorrow monday tuesday wednesday thursday friday saturday sunday'.split())
    tokens = [t for t in re.findall(r'[a-z0-9]+', normalized) if t not in ignored][:16]
    school_question = 'school' in normalized and bool(start) and any(w in normalized for w in ['is there', 'no school', 'do we', 'school on'])
    if school_question:
        tokens = []
    # Common terminology used by families and by official calendar publishers.
    terms = []
    for token in tokens:
        terms.append({'winter': ['winter', 'christmas'], 'break': ['break', 'recess'],
                      'holidays': ['holiday', 'recess', 'closed'], 'off': ['closed', 'off', 'recess'],
                      'changes': ['change'], 'games': ['game', 'basketball', 'athletic']}.get(token, [token]))
    return terms, start, end, school_question


def search_statement(query='', category='', start=None, end=None, plan=None):
    terms, natural_start, natural_end, school_question = interpret(query)
    if plan is not None:
        terms, natural_start, natural_end, school_question = plan['terms'], plan['start'], plan['end'], plan['school_question']
    if start or end:
        natural_start = natural_end = None
    start, end = start or natural_start, end or natural_end
    stmt = select(Content).join(Category).outerjoin(CalendarEntry).outerjoin(SchoolRecord).where(Content.status == 'published')
    scores = []
    if category:
        stmt = stmt.where(Category.slug == category)
    if plan and plan['record_type']:
        stmt = stmt.where(SchoolRecord.record_type == plan['record_type'])
    if plan and plan['weekday']:
        stmt = stmt.where(SchoolRecord.recurring.is_(True), SchoolRecord.weekdays.contains(plan['weekday']))
    if start:
        stmt = stmt.where(CalendarEntry.ends_on >= start)
    if end:
        stmt = stmt.where(CalendarEntry.starts_on <= end)
    if school_question:
        stmt = stmt.where(Category.slug.in_(['holidays', 'schedule', 'announcements', 'dates']))
    keyword_groups = []
    for variants in terms:
        matches = []
        for term in variants:
            pattern = f'%{term}%'
            title = Content.title.ilike(pattern)
            matches += [title, Content.description.ilike(pattern), Category.name.ilike(pattern)]
            matches += [SchoolRecord.title.ilike(pattern), SchoolRecord.details.ilike(pattern), SchoolRecord.teacher.ilike(pattern), SchoolRecord.subject.ilike(pattern), SchoolRecord.weekdays.ilike(pattern)]
            scores.append(case((title, 8), (Content.description.ilike(pattern), 2), else_=0))
        keyword_groups.append(or_(*matches))
    if terms:
        keyword_match = and_(*keyword_groups)
        stmt = stmt.where(keyword_match)
    if scores:
        stmt = stmt.order_by(sum(scores).desc())
    stmt = stmt.order_by(Content.published_at.desc(), Content.id.desc())
    return stmt, start, end, school_question


def snippet(content, query):
    text = content.description
    terms, *_ = interpret(query)
    positions = [text.lower().find(t) for variants in terms for t in variants if text.lower().find(t) >= 0]
    start = max(0, min(positions)-65) if positions else 0
    return ('…' if start else '') + text[start:start+230] + ('…' if len(text) > start+230 else '')
