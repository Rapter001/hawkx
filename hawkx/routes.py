import calendar as cal
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from flask import Blueprint, render_template, request, abort, current_app
from sqlalchemy import select, or_, text
from .extensions import db
from .models import Content, Category, CalendarEntry, Source
from .services.search import search_statement, snippet

public = Blueprint('public', __name__)


def local_today():
    return datetime.now(ZoneInfo('America/New_York')).date()


def upcoming(limit=5, holidays=False):
    stmt = select(Content).join(CalendarEntry).join(Category).where(Content.status == 'published', CalendarEntry.ends_on >= local_today())
    if holidays:
        stmt = stmt.where(Category.slug == 'holidays')
    return db.session.scalars(stmt.order_by(CalendarEntry.starts_on, Content.id).limit(limit)).all()


@public.get('/')
@public.get('/dashboard')
def home():
    news = db.session.scalars(select(Content).join(Category).where(Content.status == 'published', Category.slug.in_(['news', 'announcements', 'activities', 'information'])).order_by(Content.published_at.desc()).limit(3)).all()
    notices = db.session.scalars(select(Content).join(Category).where(Content.status == 'published', or_(Content.important.is_(True), Category.slug == 'announcements')).order_by(Content.published_at.desc()).limit(3)).all()
    return render_template('home.html', news=news, events=upcoming(4), holidays=upcoming(2, True), notices=notices)


def parse_date(name):
    value = request.args.get(name, '')
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        abort(400, 'Use dates in YYYY-MM-DD format.')


@public.get('/search')
@public.get('/browse/<category>')
def search(category=''):
    query = request.args.get('q', '').strip()[:200]
    category = category or request.args.get('category', '')
    if category and not db.session.scalar(select(Category).filter_by(slug=category)):
        abort(404)
    start, end = parse_date('from'), parse_date('to')
    if start and end and end < start:
        abort(400, 'The end date must follow the start date.')
    plan, ai_status = current_app.extensions['gemini_search'].interpret(query, local_today())
    stmt, effective_start, effective_end, school_question = search_statement(query, category, start, end, plan=plan)
    page = db.paginate(stmt, page=request.args.get('page', 1, type=int), per_page=12, error_out=False, max_per_page=12)
    args = request.args.to_dict()
    args.pop('page', None)
    args['category'] = category
    return render_template('search.html', query=query, selected=category, page=page, snippet=snippet, paging_args=args,
        effective_start=effective_start, effective_end=effective_end, school_question=school_question,
        ai_status=ai_status, search_plan=plan)


@public.get('/information/<int:content_id>')
def detail(content_id):
    item = db.get_or_404(Content, content_id)
    if item.status != 'published':
        abort(404)
    return render_template('detail.html', item=item)


@public.get('/calendar')
def calendar():
    try:
        month = date.fromisoformat(request.args.get('month', local_today().strftime('%Y-%m')) + '-01')
    except ValueError:
        abort(400, 'Use a month in YYYY-MM format.')
    if not 1901 <= month.year <= 2099:
        abort(400, 'Choose a year from 1901 to 2099.')
    last = month.replace(day=cal.monthrange(month.year, month.month)[1])
    entries = db.session.scalars(select(Content).join(CalendarEntry).where(Content.status == 'published', CalendarEntry.starts_on <= last, CalendarEntry.ends_on >= month).order_by(CalendarEntry.starts_on)).all()
    days = {day: [x for x in entries if x.event.starts_on <= day <= x.event.ends_on] for week in cal.Calendar(0).monthdatescalendar(month.year, month.month) for day in week}
    return render_template('calendar.html', month=month, entries=entries, days=days,
        weeks=cal.Calendar(0).monthdatescalendar(month.year, month.month),
        previous=(month-timedelta(days=1)).strftime('%Y-%m'), following=(last+timedelta(days=1)).strftime('%Y-%m'), view=request.args.get('view', 'grid'))


@public.get('/sources')
def sources():
    return render_template('sources.html', sources=db.session.scalars(select(Source)).all())


@public.get('/staff')
def staff_directory():
    import re
    from .services.staff_directory import URL
    query = request.args.get('q', '').strip()[:200]
    stmt = select(Content).join(Source).where(Content.status == 'published', Source.url == URL)
    for token in re.findall(r'[\w@.-]+', query)[:16]:
        token = token.replace('_', '\\_').replace('%', '\\%')
        stmt = stmt.where(or_(Content.title.ilike('%'+token+'%', escape='\\'),
                             Content.description.ilike('%'+token+'%', escape='\\')))
    page = db.paginate(stmt.order_by(Content.title, Content.id),
                       page=request.args.get('page', 1, type=int), per_page=24, error_out=False)
    return render_template('staff.html', page=page, query=query, source_url=URL)


@public.get('/tv')
def tv():
    from itertools import zip_longest
    from .models import SchoolRecord
    from .services.school_data import display_state
    today = local_today()
    current = select(Content).join(Category).outerjoin(CalendarEntry).where(
        Content.status == 'published', Category.slug != 'announcements',
        or_(CalendarEntry.id.is_(None), CalendarEntry.ends_on >= today))
    def eligible(items):
        return [item for item in items if not item.school_record or
                display_state(item.school_record, today) not in ('historical', 'cancelled')]
    news = eligible(db.session.scalars(current.where(Category.slug == 'news').order_by(Content.published_at.desc(), Content.id.desc()).limit(16)).all())
    events = eligible(db.session.scalars(current.where(CalendarEntry.id.is_not(None)).order_by(CalendarEntry.starts_on, Content.id).limit(24)).all())
    activities = eligible(db.session.scalars(current.join(SchoolRecord).where(
        SchoolRecord.record_type.in_(['club', 'program', 'tutoring', 'college_course'])).order_by(SchoolRecord.title)).all())[:40]
    # Interleave news, dates and activities; announcements use the separate live banner.
    slides, seen = [], set()
    groups = [[(label, item) for item in items] for label, items in
              [('UPCOMING EVENT', events), ('SCHOOL NEWS', news),
               ('AFTER SCHOOL', activities)]]
    for group in zip_longest(*groups):
        for entry in group:
            if entry and entry[1].id not in seen:
                slides.append(entry)
                seen.add(entry[1].id)
    slides = slides[:9]  # Three readable pages, three updates each.
    pages = [slides[i:i + 3] for i in range(0, len(slides), 3)]
    return render_template('tv.html', update_pages=pages)


@public.get('/health')
def health():
    db.session.execute(text('SELECT 1'))
    return {'status': 'ok'}


@public.get('/tv/announcement')
def tv_announcement():
    from datetime import timezone
    from flask import jsonify
    from .models import utcnow
    from .services.live_announcements import current_announcement
    item = current_announcement()
    response = jsonify(announcement={
        'id': item.id, 'message': item.message,
        'expires_at': item.expires_at.replace(tzinfo=timezone.utc).isoformat() if item.expires_at else None,
        'remaining_seconds': max(0, (item.expires_at.replace(tzinfo=timezone.utc) - utcnow()).total_seconds()) if item.expires_at else None,
    } if item else None)
    response.headers['Cache-Control'] = 'no-store, max-age=0'
    return response
