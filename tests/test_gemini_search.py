import json
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests
from sqlalchemy import select
from hawkx.extensions import db
from hawkx.models import SchoolRecord
from hawkx.services.gemini_search import validate_plan, ENDPOINT
from hawkx.services.school_data import load_csv, import_records


def plan(**changes):
    return dict({'terms': [['algebra']], 'record_type': 'tutoring', 'weekday': 'Wednesday',
                 'start': '', 'end': '', 'school_question': False}, **changes)


@pytest.fixture
def gemini(app, monkeypatch):
    app.config.update(GEMINI_API_KEY='test-key-never-real', GEMINI_FREE_TIER_CONFIRMED=True)
    response = Mock(status_code=200)
    response.json.return_value = {'candidates': [{'finishReason': 'STOP', 'content': {
        'parts': [{'text': json.dumps(plan())}]}}]}
    post = Mock(return_value=response)
    monkeypatch.setattr('hawkx.services.gemini_search.requests.post', post)
    return post


def test_automatic_search_uses_csv_records(app, client, gemini):
    with app.app_context():
        import_records(load_csv(Path(__file__).resolve().parents[1] / 'hillcrest_school_data.csv'), publish=True)
    response = client.get('/search?q=Who+teaches+algebra+on+Wednesdays?')
    assert response.status_code == 200
    assert b'Results from published school records.' in response.data
    assert b'Algebra 1 Regents tutoring' in response.data
    assert b'Recurring Wednesday' in response.data
    assert b'Date range:' not in response.data
    assert b'Geometry Regents tutoring' not in response.data
    call = gemini.call_args
    assert call.args == (ENDPOINT,)
    assert call.kwargs['headers']['x-goog-api-key'] == 'test-key-never-real'
    assert 'tools' not in call.kwargs['json']
    assert 'Quadri' not in json.dumps(call.kwargs['json'])  # no database rows sent
    assert b'test-key-never-real' not in response.data
    client.get('/search?q=Who+teaches+algebra+on+Wednesdays?&page=2')
    assert gemini.call_count == 1
    # AI cannot expose unpublished records.
    with app.app_context():
        for record in db.session.scalars(select(SchoolRecord)).all():
            record.content.status = 'draft'
        db.session.commit()
    assert b'0 results' in client.get('/search?q=Who+teaches+algebra+on+Wednesdays?').data


def test_empty_query_and_missing_setup_do_not_call_provider(app, client, gemini):
    client.get('/search')
    assert not gemini.called
    app.config['GEMINI_API_KEY'] = ''
    assert b'Showing keyword search results.' in client.get('/search?q=algebra').data
    app.config.update(GEMINI_API_KEY='test-key', GEMINI_FREE_TIER_CONFIRMED=False)
    assert b'Showing keyword search results.' in client.get('/search?q=algebra').data
    assert not gemini.called


@pytest.mark.parametrize('failure', ['quota', 'timeout', 'malformed', 'blocked', 'truncated'])
def test_failure_falls_back_and_cools_down(app, client, gemini, failure):
    if failure == 'quota':
        gemini.return_value.status_code = 429
    elif failure == 'timeout':
        gemini.side_effect = requests.Timeout('sensitive provider error')
    elif failure == 'malformed':
        gemini.return_value.json.return_value = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': 'not json'}]}}]}
    elif failure == 'blocked':
        gemini.return_value.json.return_value = {'candidates': []}
    else:
        gemini.return_value.json.return_value = {'candidates': [{'finishReason': 'MAX_TOKENS'}]}
    response = client.get('/search?q=algebra')
    assert response.status_code == 200
    assert b'temporarily unavailable' in response.data
    assert b'sensitive provider error' not in response.data
    client.get('/search?q=different')
    assert gemini.call_count == 1


def test_local_quota_does_not_break_search(client, gemini):
    for i in range(6):
        response = client.get(f'/search?q=unique{i}')
        assert response.status_code == 200
    assert gemini.call_count == 5
    assert b'temporarily unavailable' in response.data


def test_explicit_dates_override_ai_dates(app, client, gemini):
    gemini.return_value.json.return_value['candidates'][0]['content']['parts'][0]['text'] = json.dumps(
        plan(terms=[], record_type='', weekday='', start='2026-12-07', end='2026-12-13'))
    response = client.get('/search?q=next+week&from=2027-01-01')
    assert b'Date range: 2027-01-01' in response.data
    assert b'2026-12-13' not in response.data


@pytest.mark.parametrize('changes', [
    {'start': '2026-02-30'}, {'start': 123}, {'weekday': 'Funday'},
    {'record_type': 'users'}, {'terms': [['%']]}, {'terms': [['']]},
    {'terms': 'algebra'}, {'terms': [[]]}, {'school_question': 'false'},
    {'weekday': '', 'start': '2027-01-01', 'end': '2026-01-01'},
    {'start': '2027-01-01'}, {'extra': 'execute SQL'},
])
def test_invalid_plans_rejected(changes):
    with pytest.raises(ValueError):
        validate_plan(plan(**changes))


def test_cache_expiry_and_date_scope(app, gemini, monkeypatch):
    clock = Mock(return_value=1000)
    monkeypatch.setattr('hawkx.services.gemini_search.time.monotonic', clock)
    with app.app_context():
        service = app.extensions['gemini_search']
        service.interpret('math', date(2026, 12, 7))
        service.interpret('math', date(2026, 12, 7))
        assert gemini.call_count == 1
        clock.return_value = 2000
        service.interpret('math', date(2026, 12, 7))
        service.interpret('math', date(2026, 12, 8))
        assert gemini.call_count == 3
