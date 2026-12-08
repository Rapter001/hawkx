from datetime import date
import pytest
from sqlalchemy import select
from hawkx.extensions import db
from hawkx.models import Content, CalendarEntry, Category, Source, User
from hawkx.services.search import interpret
from hawkx.services.importer import parse_ics, parse_nyc, parse_school, sync_source, SCHOOL


def add_item(app, title='Winter recess', description='Schools closed for winter recess.', status='published', category='holidays', starts=None, ends=None, **kwargs):
    with app.app_context():
        c = db.session.scalar(select(Category).filter_by(slug=category))
        item = Content(title=title, description=description, status=status, category=c, **kwargs)
        if starts:
            item.event = CalendarEntry(starts_on=starts, ends_on=ends or starts)
        db.session.add(item)
        db.session.commit()
        return item.id


@pytest.mark.parametrize('path', ['/', '/search', '/browse/news', '/browse/announcements', '/calendar', '/calendar?view=list', '/sources', '/tv', '/admin/login', '/health'])
def test_public_pages(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "frame-ancestors 'none'" in response.headers['Content-Security-Policy']
    assert response.headers['X-Content-Type-Options'] == 'nosniff'


def test_unpublished_hidden_everywhere(app, client):
    item_id = add_item(app, title='Private draft', status='review', starts=date(2026,12,24))
    for path in ['/', '/search?q=Private', '/tv', '/calendar?month=2026-12']:
        assert b'Private draft' not in client.get(path).data
    assert client.get(f'/information/{item_id}').status_code == 404


def test_partial_case_insensitive_and_natural_search(app, client):
    add_item(app)
    for query in ['WINTER', 'wint', 'When is winter break?']:
        assert b'Winter recess' in client.get('/search', query_string={'q': query}).data
    assert b'Winter recess' not in client.get('/search?category=sports').data


def test_date_overlap_and_pagination(app, client):
    add_item(app, starts=date(2026,12,24), ends=date(2027,1,1))
    assert b'Winter recess' in client.get('/search?from=2026-12-28&to=2026-12-29').data
    assert b'Winter recess' not in client.get('/search?from=2027-01-02').data
    for i in range(13):
        add_item(app, title=f'Notice number {i}', category='news')
    assert b'Page 1 of 2' in client.get('/search?category=news').data
    assert b'Page 2 of 2' in client.get('/search?category=news&page=2').data


def test_date_interpretation():
    terms, start, end, _ = interpret("What's happening next week?", date(2026,12,7))
    assert (start, end) == (date(2026,12,14), date(2026,12,20))
    assert not terms
    assert interpret('Is there school on Friday?', date(2026,12,7))[1:] == (date(2026,12,11),date(2026,12,11),True)


@pytest.mark.parametrize('path', ['/calendar?month=bad', '/calendar?month=9999-12', '/search?from=oops', '/search?from=2026-12-10&to=2026-12-01'])
def test_bad_dates_are_400(client, path):
    assert client.get(path).status_code == 400


def test_admin_protection(app, client):
    assert client.get('/admin/').status_code == 302
    assert client.post('/admin/content/1/delete').status_code == 302
    with app.app_context():
        visitor = db.session.scalar(select(User).filter_by(email='visitor@example.test'))
        visitor_id = visitor.id
    with client.session_transaction() as session:
        session['_user_id'] = str(visitor_id)
        session['_fresh'] = True
    assert client.get('/admin/').status_code == 403
    assert client.post('/admin/imports/1/sync').status_code == 403


def test_login_logout_and_invalid_password(client):
    assert b'incorrect' in client.post('/admin/login', data={'email':'admin@example.test','password':'wrong'}).data
    assert client.post('/admin/login', data={'email':'admin@example.test','password':'test-password-long'}).status_code == 302
    assert client.get('/admin/').status_code == 200
    assert client.post('/admin/logout').status_code == 302
    assert client.get('/admin/').status_code == 302


def test_crud_publication_and_xss(app, admin_client):
    with app.app_context():
        cat_id = db.session.scalar(select(Category).filter_by(slug='news')).id
    payload = {'title':'Student update', 'description':'<script>alert(1)</script>', 'category_id':cat_id, 'author':'School editor', 'status':'draft'}
    assert admin_client.post('/admin/content/new', data=payload).status_code == 302
    with app.app_context():
        item_id = db.session.scalar(select(Content).filter_by(title='Student update')).id
    assert admin_client.get(f'/information/{item_id}').status_code == 404
    assert admin_client.post(f'/admin/content/{item_id}/publish').status_code == 302
    response = admin_client.get(f'/information/{item_id}')
    assert b'&lt;script&gt;' in response.data
    assert b'<script>alert' not in response.data
    payload.update(title='Updated news',status='published')
    assert admin_client.post(f'/admin/content/{item_id}/edit',data=payload).status_code == 302
    assert b'Updated news' in admin_client.get(f'/information/{item_id}').data
    assert admin_client.post(f'/admin/content/{item_id}/unpublish').status_code == 302
    assert admin_client.get(f'/information/{item_id}').status_code == 404
    assert admin_client.post(f'/admin/content/{item_id}/delete').status_code == 302
    with app.app_context():
        assert db.session.get(Content,item_id) is None


def test_import_requires_verification(app, admin_client):
    with app.app_context():
        source_id = db.session.scalar(select(Source).filter_by(url=SCHOOL)).id
    item_id = add_item(app, status='review', source_id=source_id, external_id='test')
    admin_client.post(f'/admin/content/{item_id}/publish')
    assert admin_client.get(f'/information/{item_id}').status_code == 404
    with app.app_context():
        cat_id=db.session.get(Content,item_id).category_id
    payload={'title':'Verified import','description':'Checked against the official source.','category_id':cat_id,'status':'published','author':'Reviewer'}
    assert b'Verify imported' in admin_client.post(f'/admin/content/{item_id}/edit',data=payload).data
    payload['verified']='y'
    assert admin_client.post(f'/admin/content/{item_id}/edit',data=payload).status_code == 302
    assert admin_client.get(f'/information/{item_id}').status_code == 200


def test_unsafe_url_rejected(app, admin_client):
    with app.app_context():
        category_id=db.session.scalar(select(Category)).id
    response=admin_client.post('/admin/content/new',data={'title':'Bad','description':'Test','category_id':category_id,'status':'draft','author':'Editor','source_url':'javascript:alert(1)'})
    assert b'complete HTTPS URL' in response.data


def test_csrf(app, client):
    app.config['WTF_CSRF_ENABLED']=True
    assert client.post('/admin/login',data={'email':'admin@example.test','password':'test-password-long'}).status_code == 400


def test_categories(app, admin_client):
    assert admin_client.post('/admin/categories',data={'name':'Community','slug':'community'}).status_code == 302
    with app.app_context():
        category_id=db.session.scalar(select(Category).filter_by(slug='community')).id
        core_id=db.session.scalar(select(Category).filter_by(slug='news')).id
    assert admin_client.post(f'/admin/categories/{category_id}',data={'name':'Community life','slug':'community'}).status_code == 302
    admin_client.post(f'/admin/categories/{category_id}/delete')
    admin_client.post(f'/admin/categories/{core_id}/delete')
    with app.app_context():
        assert db.session.get(Category,category_id) is None
        assert db.session.get(Category,core_id) is not None


ICS = b'''BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//EN
BEGIN:VEVENT
UID:winter-test
DTSTART;VALUE=DATE:20261224
DTEND;VALUE=DATE:20270102
SUMMARY:Winter recess
DESCRIPTION:Schools closed.
END:VEVENT
BEGIN:VEVENT
UID:club-test
DTSTART;TZID=America/New_York:20261208T160000
DTEND;TZID=America/New_York:20261208T170000
RRULE:FREQ=WEEKLY;COUNT=3
SUMMARY:Club meeting
END:VEVENT
END:VCALENDAR'''


def test_ics_end_exclusive_recurrence_timezone():
    rows=list(parse_ics(ICS,'https://example.test/calendar',today=date(2026,12,7)))
    winter=next(r for r in rows if r['title']=='Winter recess')
    assert winter['ends_on']==date(2027,1,1)
    meetings=[r for r in rows if r['title']=='Club meeting']
    assert len(meetings)==3
    assert len({r['external_id'] for r in meetings})==3
    assert meetings[0]['time_label']=='4:00 PM ET'


def test_parsers_strip_external_markup():
    rows=list(parse_school(b'<div class="w-slide"><h1>Announcement</h1><p>Hello<script>bad()</script></p></div>'))
    assert rows[0]['title']=='Announcement'
    assert 'bad()' not in rows[0]['description']
    rows=list(parse_nyc(b'<table><tr><td>December 24-January 1</td><td>Thursday</td><td>Winter recess, schools closed</td></tr></table>'))
    assert rows[0]['ends_on']==date(2027,1,1)


def test_sync_dedup_change_review_and_failure(app,monkeypatch):
    from hawkx.services import importer
    html=b'<div class="w-slide"><h1>Source notice</h1><p>Original information.</p></div>'
    monkeypatch.setattr(importer,'fetch',lambda _:html)
    with app.app_context():
        source=db.session.scalar(select(Source).filter_by(url=SCHOOL))
        assert sync_source(source).count==1
        assert sync_source(source).count==0
        item=db.session.scalar(select(Content))
        item.status,item.verified='published',True
        db.session.commit()
        monkeypatch.setattr(importer,'fetch',lambda _:html.replace(b'Original',b'Changed'))
        assert sync_source(source).count==1
        assert item.status=='review' and not item.verified
        assert db.session.query(Content).count()==1
        monkeypatch.setattr(importer,'fetch',lambda _:b'<html>No expected content</html>')
        assert sync_source(source).status=='failed'
        assert 'Changed' in item.description


@pytest.mark.parametrize('path',['/admin/','/admin/content/new','/admin/categories','/admin/imports'])
def test_admin_templates(admin_client,path):
    assert admin_client.get(path).status_code==200
