from pathlib import Path
import hashlib
import pytest
from bs4 import BeautifulSoup
from sqlalchemy import select, func, create_engine, MetaData, text
from sqlalchemy.exc import IntegrityError
from flask_migrate import upgrade
from hawkx import create_app
from hawkx.database import database_url
from hawkx.extensions import db
from hawkx.models import EmailSubscriber, Source


def test_signup_and_duplicate(client, app):
    assert client.get('/email-list').status_code == 200
    data = {'email': ' Student@Example.com ', 'consent': 'y'}
    for _ in range(2):
        response = client.post('/email-list', data=data, follow_redirects=True)
        assert response.status_code == 200
        assert b'Your email is on the list' in response.data
    with app.app_context():
        rows = db.session.scalars(select(EmailSubscriber)).all()
        assert len(rows) == 1 and rows[0].email == 'student@example.com'
        assert rows[0].joined_at and rows[0].consent_version == 'school-updates-v1'
    assert b'student@example.com' not in client.get('/email-list').data
    assert b'student@example.com' not in client.get('/search?q=student').data


@pytest.mark.parametrize('data', [{'email':'bad','consent':'y'}, {'email':'valid@example.com'},
                                {'email':'x\r\n@example.com','consent':'y'}])
def test_signup_validation(client, app, data):
    assert client.post('/email-list', data=data).status_code == 400
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(EmailSubscriber)) == 0


def test_signup_csrf_and_staff_privacy(app, client, admin_client):
    app.config['WTF_CSRF_ENABLED'] = True
    assert client.post('/email-list', data={'email':'student@example.com','consent':'y'}).status_code == 400
    token = BeautifulSoup(client.get('/email-list').data, 'html.parser').select_one('[name=csrf_token]')['value']
    assert client.post('/email-list', data={'email':'student@example.com','consent':'y','csrf_token':token}).status_code == 303
    response = admin_client.get('/admin/email-list')
    assert b'student@example.com' in response.data
    assert response.headers['Cache-Control'] == 'no-store'
    with app.app_context():
        sid = db.session.scalar(select(EmailSubscriber.id))
    assert app.test_client().get('/admin/email-list').status_code == 302
    assert app.test_client().post(f'/admin/email-list/{sid}/remove').status_code == 400
    token = BeautifulSoup(response.data, 'html.parser').select_one('[name=csrf_token]')['value']
    assert admin_client.post(f'/admin/email-list/{sid}/remove',data={'csrf_token':token}).status_code == 303


def test_signup_rate_limit(app):
    # A fresh factory initializes enabled limiter hooks.
    limited = create_app({'TESTING':True, 'SECRET_KEY':'test', 'SQLALCHEMY_DATABASE_URI':'sqlite://',
                          'WTF_CSRF_ENABLED':False, 'RATELIMIT_ENABLED':True, 'RATELIMIT_STORAGE_URI':'memory://'})
    with limited.app_context():
        db.create_all()
        client = limited.test_client()
        for _ in range(5):
            assert client.post('/email-list',data={'email':'bad'}).status_code == 400
        assert client.post('/email-list',data={'email':'bad'}).status_code == 429
        db.drop_all()


def test_mysql_config_password_and_no_legacy_fallback(monkeypatch):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setenv('MYSQL_PASSWORD', 'p@ss:/#word')
    url = database_url()
    assert url.drivername == 'mysql+pymysql' and url.password == 'p@ss:/#word'
    assert url.query['charset'] == 'utf8mb4'
    monkeypatch.setenv('DATABASE_URL','sqlite:///old.db')
    with pytest.raises(RuntimeError,match='MySQL'):
        database_url()


def test_source_url_hash_and_duplicate(app):
    with app.app_context():
        url = 'https://www.hillcrestweb.com/' + 'a'*1900
        source = Source(name='Long URL',url=url,kind='html')
        db.session.add(source)
        db.session.commit()
        assert source.url == url
        assert source.url_digest == hashlib.sha256(url.encode()).hexdigest()
        db.session.add(Source(name='Duplicate',url=url,kind='html'))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_schema_upgrade_preserves_source_urls(tmp_path):
    legacy_path = tmp_path / 'legacy.db'
    app = create_app({'TESTING':True,'SECRET_KEY':'test','SQLALCHEMY_DATABASE_URI':f'sqlite:///{legacy_path}',
                      'RATELIMIT_STORAGE_URI':'memory://'})
    with app.app_context():
        upgrade(revision='5e9de65134c8')
        with db.engine.begin() as conn:
            conn.execute(text("INSERT INTO source(id,name,url,kind,scope) VALUES(1,'Test','https://school.example/','html','school')"))
        upgrade()
        assert db.session.get(Source,1).url_digest == hashlib.sha256(b'https://school.example/').hexdigest()
        assert db.session.get(Source,1).url == 'https://school.example/'
