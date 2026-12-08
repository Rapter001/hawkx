import pytest
from sqlalchemy import select, func
from hawkx.extensions import db
from hawkx.models import Content, SchoolRecord
from hawkx.services.staff_directory import URL, collect, parse_page, import_contacts


def html(name='Smith Jane', email='JSmith@schools.nyc.gov', role='Teacher', next_page=False):
    return f'''<h2 class="heading-95">Teachers</h2><div class="w-dyn-item">
    <h2 fs-cmsfilter-field="StaffName-7">{name}</h2><h3 class="heading-94">{role}</h3>
    <a href="mailto:{email}">Contact</a></div>''' + ('<a class="w-pagination-next" href="?staff_page=2">Next</a>' if next_page else '')


def test_pagination_duplicates_and_roles():
    seen=[]
    def fetch(url):
        seen.append(url)
        return html(next_page=True) if url == URL else html(role='Director') + html('Jones Pat','PJones@schools.nyc.gov')
    result=collect(fetch)
    assert len(seen)==2 and len(result['contacts'])==2
    smith=next(c for c in result['contacts'] if c['name']=='Smith Jane')
    assert smith['roles']==['Teacher','Director']
    assert result['source_url']==URL


def test_empty_invalid_and_unsafe_pagination():
    with pytest.raises(ValueError):parse_page('<html>No staff</html>')
    records,_=parse_page(html(email='not-an-email'))
    assert records[0]['email']==''
    with pytest.raises(ValueError,match='pagination'):
        collect(lambda url:html()+'<a class="w-pagination-next" href="https://example.com/private">Next</a>')


def test_staff_import_search_and_reimport(app,client):
    snapshot=collect(lambda url:html())
    with app.app_context():
        assert import_contacts(snapshot,publish=True)==(1,0)
        assert import_contacts(snapshot,publish=True)==(0,1)
        assert db.session.scalar(select(func.count()).select_from(SchoolRecord))==1
    for path in ['/staff?q=Jane+Smith','/search?q=Smith','/school/contacts?q=Smith']:
        response=client.get(path)
        assert response.status_code==200
        assert b'mailto:JSmith@schools.nyc.gov' in response.data
        assert b'Smith Jane' in response.data
    with app.app_context():
        snapshot['contacts'][0]['email']=''
        import_contacts(snapshot,publish=True)
        assert db.session.scalar(select(func.count()).select_from(SchoolRecord))==1
        item=db.session.scalar(select(Content).where(Content.title=='Smith Jane'))
        assert 'JSmith@schools.nyc.gov' in item.description
        item.status='draft';db.session.commit()
    assert b'Smith Jane' not in client.get('/staff?q=Smith').data


def test_no_email_is_not_invented(app,client):
    with app.app_context():
        import_contacts(collect(lambda url:html(email='')),publish=True)
    response=client.get('/staff?q=Smith')
    assert b'Email not published' in response.data
    assert b'mailto:' not in response.data
