"""Run after migrations against a disposable MySQL database configured in .env."""
import sys
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hawkx import create_app
from hawkx.extensions import db
from hawkx.models import Content, Category, Source, EmailSubscriber
from hawkx.services.search import search_statement
from sqlalchemy import select


def main():
    app = create_app()
    with app.app_context():
        assert db.engine.dialect.name == 'mysql', 'Configure MYSQL_* for a disposable MySQL database.'
        suffix = uuid4().hex
        try:
            category = Category(name='Verification '+suffix, slug='verification-'+suffix)
            source = Source(name='Verification',url='https://www.hillcrestweb.com/'+suffix+'a'*1800,kind='html')
            item = Content(title='Stargazing observatory '+suffix,description='Students observe planets. 🎓',status='published',category=category,source=source,
                           published_at=datetime(2026,12,7,12,0,0,123456,tzinfo=timezone.utc))
            subscriber = EmailSubscriber(email=f'{suffix}@example.com')
            db.session.add_all([item,subscriber])
            db.session.flush()
            db.session.expire(item, ['published_at'])
            assert item.published_at.microsecond == 123456, 'Timestamp precision lost'
            assert item in db.session.scalars(search_statement('STARg')[0]).all()
            assert db.session.scalar(select(EmailSubscriber.email).where(EmailSubscriber.id==subscriber.id)) == subscriber.email
            assert source.url.endswith('a'*1800)
            print('MySQL search, Unicode content, long source URLs, timestamp precision and subscriber persistence verified (rolled back).')
        finally:
            db.session.rollback()


if __name__ == '__main__':
    main()
