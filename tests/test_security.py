from bs4 import BeautifulSoup
import pytest
from hawkx import create_app
from hawkx.extensions import db


def test_real_csrf_login_flow(app, client):
    app.config['WTF_CSRF_ENABLED'] = True
    html = client.get('/admin/login').data
    token = BeautifulSoup(html, 'html.parser').select_one('[name=csrf_token]')['value']
    response = client.post('/admin/login', data={'email':'admin@example.test','password':'test-password-long','csrf_token':token})
    assert response.status_code == 302
    assert client.get('/admin/').status_code == 200
    assert client.post('/admin/logout').status_code == 400
    html = client.get('/admin/').data
    token = BeautifulSoup(html, 'html.parser').select_one('[name=csrf_token]')['value']
    assert client.post('/admin/logout',data={'csrf_token':token}).status_code == 302


def test_login_rate_limit():
    app = create_app({'TESTING':True,'SECRET_KEY':'rate-limit-test','SQLALCHEMY_DATABASE_URI':'sqlite://','WTF_CSRF_ENABLED':False,'RATELIMIT_ENABLED':True,'RATELIMIT_STORAGE_URI':'memory://'})
    with app.app_context():
        db.create_all()
    client = app.test_client()
    for _ in range(5):
        assert client.post('/admin/login',data={'email':'nobody@example.test','password':'invalid'}).status_code == 200
    assert client.post('/admin/login',data={'email':'nobody@example.test','password':'invalid'}).status_code == 429
    with app.app_context():
        db.drop_all()


def test_untrusted_host(client):
    assert client.get('/',headers={'Host':'attacker.example'}).status_code == 400


def test_production_fails_closed(monkeypatch):
    monkeypatch.setenv('APP_ENV','production')
    monkeypatch.setenv('SECRET_KEY','short')
    with pytest.raises(RuntimeError,match='SECRET_KEY'):
        create_app()
    monkeypatch.setenv('SECRET_KEY','s'*40)
    monkeypatch.setenv('DATABASE_URL','sqlite:///bad.db')
    with pytest.raises(RuntimeError,match='MySQL'):
        create_app()
    monkeypatch.setenv('DATABASE_URL','mysql+pymysql://test:test@localhost/test')
    monkeypatch.setenv('RATELIMIT_STORAGE_URI','memory://')
    with pytest.raises(RuntimeError,match='rate-limit storage'):
        create_app()
