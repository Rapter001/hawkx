from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from sqlalchemy import select, func
from hawkx.extensions import db
from hawkx.models import LiveAnnouncement, User, utcnow


def test_manual_publish_replace_clear(admin_client, app):
    public = app.test_client()
    assert public.get('/tv/announcement').json == {'announcement': None}
    assert admin_client.post('/admin/live-announcement', data={'message':'First update','expiry_mode':'manual'}).status_code == 303
    item = public.get('/tv/announcement').json['announcement']
    assert item['message'] == 'First update' and item['expires_at'] is None
    assert item['remaining_seconds'] is None
    assert 'author_id' not in item
    assert admin_client.post('/admin/live-announcement', data={'message':'Replacement','expiry_mode':'manual'}).status_code == 303
    assert public.get('/tv/announcement').json['announcement']['message'] == 'Replacement'
    assert admin_client.post('/admin/live-announcement/clear').status_code == 303
    assert public.get('/tv/announcement').json == {'announcement': None}
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(LiveAnnouncement)) == 3


def test_scheduled_new_york_and_expiry(admin_client, app):
    future = (datetime.now(ZoneInfo('America/New_York')) + timedelta(hours=2)).replace(second=0,microsecond=0)
    response = admin_client.post('/admin/live-announcement', data={
        'message':'Scheduled update','expiry_mode':'scheduled','clear_date':future.strftime('%Y-%m-%d'), 'clear_hour':str(future.hour % 12 or 12), 'clear_minute':str(future.minute), 'clear_period':future.strftime('%p')})
    assert response.status_code == 303
    public = app.test_client()
    item = public.get('/tv/announcement').json['announcement']
    assert datetime.fromisoformat(item['expires_at']) == future
    assert 0 < item['remaining_seconds'] <= 7200
    with app.app_context():
        announcement = db.session.scalar(select(LiveAnnouncement))
        announcement.expires_at = utcnow() - timedelta(seconds=1)
        db.session.commit()
    assert public.get('/tv/announcement').json['announcement'] is None


def test_invalid_and_missing_expiry(admin_client):
    for data in [
        {'message':'','expiry_mode':'manual'},
        {'message':'a'*301,'expiry_mode':'manual'},
        {'message':'hello','expiry_mode':'unknown'},
        {'message':'hello','expiry_mode':'scheduled'},
        {'message':'hello','expiry_mode':'scheduled','clear_date':'2000-01-01','clear_hour':'12','clear_minute':'0','clear_period':'PM'},
        {'message':'hello','expiry_mode':'scheduled','clear_date':'2027-03-14','clear_hour':'2','clear_minute':'30','clear_period':'AM'},
        {'message':'hello','expiry_mode':'scheduled','clear_date':'2027-11-07','clear_hour':'1','clear_minute':'30','clear_period':'AM'},
    ]:
        assert admin_client.post('/admin/live-announcement',data=data).status_code == 400


def test_admin_required_and_csrf(app, client, admin_client):
    public = app.test_client()
    assert public.post('/admin/live-announcement',data={'message':'No','expiry_mode':'manual'}).status_code == 302
    assert public.post('/admin/live-announcement/clear').status_code == 302
    with app.app_context():
        visitor = db.session.scalar(select(User).where(User.is_admin.is_(False)))
        visitor_id = str(visitor.id)
    with public.session_transaction() as session:
        session['_user_id'] = visitor_id
        session['_fresh'] = True
    assert public.get('/admin/live-announcement').status_code == 403
    assert public.post('/admin/live-announcement/clear').status_code == 403
    app.config['WTF_CSRF_ENABLED'] = True
    assert admin_client.post('/admin/live-announcement',data={'message':'No','expiry_mode':'manual'}).status_code == 400
    assert admin_client.post('/admin/live-announcement/clear').status_code == 400
    response = admin_client.get('/admin/live-announcement')
    assert response.headers['Cache-Control'] == 'no-store'
    token = BeautifulSoup(response.data,'html.parser').select_one('[name=csrf_token]')['value']
    assert admin_client.post('/admin/live-announcement',data={'message':'Yes','expiry_mode':'manual','csrf_token':token}).status_code == 303


def test_plain_text_and_screen_polling(admin_client, app):
    message = '<script>alert(1)</script>'
    admin_client.post('/admin/live-announcement',data={'message':message,'expiry_mode':'manual'})
    html = admin_client.get('/admin/live-announcement').data
    assert b'&lt;script&gt;' in html and message.encode() not in html
    response = app.test_client().get('/tv/announcement')
    assert response.json['announcement']['message'] == message
    assert 'no-store' in response.headers['Cache-Control']
    assert b'id="live-announcement"' in app.test_client().get('/tv').data


def test_expired_replacement_does_not_restore_previous_banner(admin_client, app):
    admin_client.post('/admin/live-announcement',data={'message':'Old indefinite','expiry_mode':'manual'})
    with app.app_context():
        admin = db.session.scalar(select(User).where(User.is_admin.is_(True)))
        db.session.add(LiveAnnouncement(message='Expired replacement',author_id=admin.id,expires_at=utcnow()-timedelta(minutes=1)))
        db.session.commit()
    assert app.test_client().get('/tv/announcement').json['announcement'] is None
