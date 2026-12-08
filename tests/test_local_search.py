from datetime import date
from sqlalchemy import select
from hawkx.extensions import db
from hawkx.models import Content, Category, CalendarEntry


def test_search_uses_database_without_external_requests(app, client, monkeypatch):
    def forbid_network(*args, **kwargs):
        raise AssertionError('Search must not call an external API')
    monkeypatch.setattr('requests.sessions.Session.request', forbid_network)
    monkeypatch.setenv('GEMINI_API_KEY', 'unused-legacy-setting')
    monkeypatch.setattr('hawkx.services.search.datetime', FixedDateTime)
    with app.app_context():
        category = db.session.scalar(select(Category).where(Category.slug == 'events'))
        db.session.add(Content(title='Astronomy club meeting', description='Evening telescope session',
                               status='published', category=category,
                               event=CalendarEntry(starts_on=date(2026,12,9), ends_on=date(2026,12,9))))
        db.session.commit()
    for query in ['Astronomy', 'telescope', 'What is happening tomorrow?']:
        response = client.get('/search', query_string={'q':query})
        assert response.status_code == 200
        assert b'Astronomy club meeting' in response.data
        assert b'AI search' not in response.data
    assert 'gemini_search' not in app.extensions


class FixedDateTime:
    @staticmethod
    def now(zone):
        from datetime import datetime
        return datetime(2026,12,8,12,tzinfo=zone)
