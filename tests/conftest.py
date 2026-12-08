import pytest
from hawkx import create_app
from hawkx.extensions import db
from hawkx.models import User


@pytest.fixture
def app():
    app = create_app({'TESTING': True, 'SECRET_KEY': 'test-only-key', 'SQLALCHEMY_DATABASE_URI': 'sqlite://', 'WTF_CSRF_ENABLED': False, 'RATELIMIT_ENABLED': False, 'GEMINI_API_KEY': '', 'GEMINI_FREE_TIER_CONFIRMED': False})
    with app.app_context():
        db.create_all()
        result = app.test_cli_runner().invoke(args=['setup'])
        assert result.exit_code == 0, result.output
        admin = User(email='admin@example.test', is_admin=True)
        admin.set_password('test-password-long')
        visitor = User(email='visitor@example.test', is_admin=False)
        visitor.set_password('test-password-long')
        db.session.add_all([admin, visitor])
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def admin_client(client):
    response = client.post('/admin/login', data={'email':'admin@example.test', 'password':'test-password-long'})
    assert response.status_code == 302
    return client
