import csv
from datetime import date
from pathlib import Path
import pytest
from sqlalchemy import select, func
from hawkx.extensions import db
from hawkx.models import Content, SchoolRecord, CalendarEntry, Category
from hawkx.services.school_data import load_csv,normalize_rows,normalize_row,import_records,display_state,extract_weekdays,COLUMNS

DATA = Path(__file__).resolve().parents[1]/'hillcrest_school_data.csv'


@pytest.fixture
def school_app(app):
    with app.app_context():
        result=load_csv(DATA)
        import_records(result,publish=True)
    return app


def row(**changes):
    record=dict(type='tutoring',title='Algebra 1 Regents tutoring',date_or_day='Wednesday',start_time='4:00 PM',end_time='6:00 PM',location='Room 308',details='Wednesday; teacher Quadri.',source_url='https://www.hillcrestweb.com/',status='recurring_schedule_verify_dates',last_checked='2026-12-07')
    record.update(changes)
    return record


def test_actual_csv_types_and_uncertainty():
    result=load_csv(DATA)
    assert len(result.records)==58
    assert not result.issues
    assert len({r['record_type'] for r in result.records})==7
    courses=[r for r in result.records if r['record_type']=='college_course']
    assert all(r['recurring'] and not r['date_confirmed'] and r['warnings'] for r in courses)
    assert next(r for r in result.records if r['title']=='Algebra 1 Regents tutoring')['teacher']=='Quadri'
    assert next(r for r in result.records if r['title']=='College Algebra')['weekdays']=='Tuesday,Wednesday,Thursday,Friday'


@pytest.mark.parametrize('section',['','events','tutoring','clubs','programs','college-now','resources','contacts'])
def test_directory_routes(school_app,section):
    response=school_app.test_client().get('/school/'+section)
    assert response.status_code==200
    assert b'last checked 2026-12-07' in response.data


def test_tutoring_filters_and_global_search(school_app):
    client=school_app.test_client()
    response=client.get('/school/tutoring?subject=Algebra+1&teacher=Quadri&weekday=Wednesday')
    assert b'1 record' in response.data and b'Room 308' in response.data
    assert b'0 records' in client.get('/school/tutoring?teacher=Quadri&weekday=Friday').data
    assert b'Algebra 1 Regents tutoring' in client.get('/search?q=Quadri').data
    assert b'Bell Schedule' in client.get('/search?q=Bell+Schedule').data
    assert b'Weightlifting' in client.get('/school/clubs?weekday=Monday').data
    assert b'2 records' in client.get('/school/contacts').data
    assert b'mailto:ELopez89@schools.nyc.gov' in client.get('/school/contacts').data


def test_historical_and_unconfirmed_not_upcoming(school_app):
    with school_app.app_context():
        past=db.session.scalar(select(SchoolRecord).where(SchoolRecord.title=='New Visions High School Fair'))
        assert display_state(past,date(2026,12,7))=='historical'
        courses=db.session.scalars(select(SchoolRecord).where(SchoolRecord.record_type=='college_course')).all()
        assert all(c.content.event is None for c in courses)
        clubs=db.session.scalars(select(SchoolRecord).where(SchoolRecord.record_type=='club')).all()
        assert all(c.content.event is None for c in clubs)
    client=school_app.test_client()
    assert b'English 101' not in client.get('/school/?status=upcoming').data
    assert b'English 101' in client.get('/school/college-now?status=unconfirmed').data
    assert b'unconfirmed year' in client.get('/school/college-now').data


def test_import_idempotent_and_preserves_sparse_data(app):
    with app.app_context():
        assert import_records(normalize_rows([row()]),publish=True)['created']==1
        assert import_records(normalize_rows([row()]),publish=True)['unchanged']==1
        sparse=row(details='',location='',source_url='',start_time='',last_checked='2026-12-08')
        import_records(normalize_rows([sparse]),publish=True)
        record=db.session.scalar(select(SchoolRecord))
        assert record.location=='Room 308' and 'Quadri' in record.details
        assert record.start_time=='4:00 PM'
        assert db.session.scalar(select(func.count(SchoolRecord.id)))==1
        assert record.last_checked=='2026-12-08'
        assert import_records(normalize_rows([row(location='Wrong',last_checked='2026-12-01')]),publish=True)['stale']==1
        assert record.location=='Room 308'


def test_duplicate_rows_and_malformed_rows(tmp_path):
    path=tmp_path/'test.csv'
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=COLUMNS);writer.writeheader();writer.writerow(row());writer.writerow(row(details=''))
        f.write('tutoring,Bad,,,,,,,,,,extra\n')
        writer.writerow(row(type='unknown'));writer.writerow(row(title=''))
    result=load_csv(path)
    assert len(result.records)==1 and result.duplicates==1 and len(result.issues)==3
    assert 'Quadri' in result.records[0]['details']


def test_invalid_dates_and_urls_retained_safely(school_app):
    with school_app.app_context():
        result=normalize_rows([row(type='event',title='Unconfirmed item',date_or_day='2026-02-30',details='<script>alert(1)</script>',source_url='javascript:alert(1)',last_checked='bad',status='unconfirmed')])
        import_records(result,publish=True)
        record=db.session.scalar(select(SchoolRecord).where(SchoolRecord.title=='Unconfirmed item'))
        assert record.content.event is None
        record_id=record.content_id
    html=school_app.test_client().get(f'/information/{record_id}').data
    assert b'&lt;script&gt;' in html
    assert b'href="javascript:' not in html
    assert b'2026-02-30' in html and b'last checked bad' in html


def test_existing_event_is_linked_without_overwriting(app):
    with app.app_context():
        category=db.session.scalar(select(Category).where(Category.slug=='events'))
        item=Content(title='Almost, Maine',description='Existing trusted description',status='published',category=category)
        item.event=CalendarEntry(starts_on=date(2026,12,8),ends_on=date(2026,12,8),location='Black Box Theatre, room 264')
        db.session.add(item);db.session.commit()
        data=row(type='event',title='Almost, Maine – Hillcrest Senior Theater',date_or_day='2026-12-08',details='CSV details',location='Black Box Theatre, Room 264',status='upcoming')
        counts=import_records(normalize_rows([data]),publish=True)
        assert counts['linked']==1
        assert db.session.scalar(select(func.count(Content.id)))==1
        assert item.description=='Existing trusted description'
        assert item.school_record.details=='CSV details'


def test_empty_import_is_non_destructive(school_app,tmp_path):
    path=tmp_path/'empty.csv';path.write_text(','.join(COLUMNS)+'\n')
    with school_app.app_context():
        with pytest.raises(ValueError,match='No valid records'):
            import_records(load_csv(path))
        assert db.session.scalar(select(func.count(SchoolRecord.id)))==58


def test_missing_headers_and_bad_csv(tmp_path):
    path=tmp_path/'bad.csv';path.write_text('foo,bar\n1,2\n')
    with pytest.raises(ValueError,match='headers'):
        load_csv(path)
    path.write_text('type,title\nevent,"unterminated\n')
    with pytest.raises(csv.Error):
        load_csv(path)


def test_weekday_ranges():
    assert extract_weekdays('Tue-Fri')==['Tuesday','Wednesday','Thursday','Friday']
    assert extract_weekdays('Mon/Wed')==['Monday','Wednesday']
    assert extract_weekdays('Monday-Friday')==list(('Monday','Tuesday','Wednesday','Thursday','Friday'))


def test_invalid_range_does_not_turn_into_confirmed_day():
    record=normalize_row(row(type='event',date_or_day='2026-12-08/2026-99-99',details='Event information',status='upcoming'))
    assert record['starts_on'] is None and not record['date_confirmed']


def test_dry_run_and_unpublished(school_app):
    result=school_app.test_cli_runner().invoke(args=['import-school-data',str(DATA),'--dry-run'])
    assert result.exit_code==0 and '58 valid records' in result.output
    with school_app.app_context():
        record=db.session.scalar(select(SchoolRecord).where(SchoolRecord.title=='Bell Schedule'))
        record.content.status='draft';db.session.commit()
    assert b'Bell Schedule' not in school_app.test_client().get('/school/resources?q=Bell').data


def test_branding_and_pagination(school_app):
    client=school_app.test_client()
    home=client.get('/').data
    assert b'Where Every Day Counts.' in home
    assert b'images/hillcrest-logo.png' in home
    assert b'Page 2 of 2' in client.get('/school/clubs?page=2').data
