"""Bounded official directory collection and idempotent contact import."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit, parse_qsl, unquote
from zoneinfo import ZoneInfo
import click
import requests
from bs4 import BeautifulSoup
from email_validator import validate_email, EmailNotValidError
from sqlalchemy import select
from ..extensions import db
from ..models import Content, Category, Source, SchoolRecord, utcnow
from .school_data import normalize_row

URL = 'https://www.hillcrestweb.com/staff-directory'


def allowed_page(url):
    parts = urlsplit(url)
    return (parts.scheme == 'https' and parts.netloc == 'www.hillcrestweb.com' and
            parts.path == '/staff-directory' and not parts.fragment and
            all(key.endswith('_page') and value.isdigit() and 1 <= int(value) <= 20
                for key, value in parse_qsl(parts.query)))


def parse_page(html):
    soup = BeautifulSoup(html, 'html.parser')
    records = []
    for heading in soup.select('[fs-cmsfilter-field^="StaffName"]'):
        card = heading.find_parent(class_='w-dyn-item')
        if not card:
            raise ValueError('Staff directory structure changed.')
        name = heading.get_text(' ', strip=True)
        role = card.select_one('.heading-94')
        department = heading.find_previous('h2', class_='heading-95')
        anchor = card.select_one('a[href^="mailto:"]')
        email = unquote(anchor['href'][7:].split('?')[0]).strip() if anchor else ''
        if email:
            try:
                validate_email(email, check_deliverability=False)
            except EmailNotValidError:
                email = ''  # Never construct or guess missing/invalid addresses.
        if name:
            records.append(dict(name=name, email=email,
                                role=role.get_text(' ', strip=True) if role else '',
                                department=department.get_text(' ', strip=True) if department else ''))
    if not records:
        raise ValueError('No staff cards found; existing contacts were not changed.')
    return records, [a['href'] for a in soup.select('a.w-pagination-next[href]')]


def collect(fetcher=None):
    def fetch(url):
        with requests.get(url, timeout=(5, 25), allow_redirects=False, stream=True,
                          headers={'User-Agent':'HawkX/1.0 school-contact-directory'}) as response:
            response.raise_for_status()
            if response.is_redirect:
                raise ValueError('Directory redirected; review the source before importing.')
            body = bytearray()
            for chunk in response.iter_content(65536):
                body.extend(chunk)
                if len(body) > 5_000_000:
                    raise ValueError('Directory page exceeds 5 MB.')
            return bytes(body)
    fetcher = fetcher or fetch
    queue, visited, contacts = [URL], set(), {}
    while queue:
        url = queue.pop(0)
        if url in visited:
            continue
        if not allowed_page(url) or len(visited) >= 20:
            raise ValueError('Unexpected directory pagination; import cancelled.')
        visited.add(url)
        records, links = parse_page(fetcher(url))
        for record in records:
            key = record['email'].casefold() or 'name:' + record['name'].casefold()
            item = contacts.setdefault(key, dict(name=record['name'], email=record['email'], roles=[], departments=[], aliases=[]))
            for field, value in [('roles', record['role']), ('departments', record['department']), ('aliases', record['name'])]:
                if value and value not in item[field]:
                    item[field].append(value)
        queue.extend(urljoin(url, link) for link in links)
    return {'source_url': URL, 'last_checked': datetime.now(ZoneInfo('America/New_York')).date().isoformat(),
            'pages': len(visited), 'contacts': sorted(contacts.values(), key=lambda x:x['name'].casefold())}


def import_contacts(snapshot, publish=False):
    contacts = snapshot['contacts']
    if not contacts or snapshot['source_url'] != URL:
        raise ValueError('Invalid or empty staff directory.')
    source = db.session.scalar(select(Source).where(Source.url == URL))
    if not source:
        source = Source(name='Hillcrest official staff directory',url=URL,kind='staff',scope='school')
        db.session.add(source)
        db.session.flush()
    existing = db.session.scalars(select(Content).where(Content.source_id == source.id)).all()
    if len(contacts) < len(existing) * .7:
        raise ValueError('Directory unexpectedly shrank; existing contacts were left unchanged.')
    category = db.session.scalar(select(Category).where(Category.slug == 'contacts'))
    if not category:
        category = Category(slug='contacts',name='Contact Information')
        db.session.add(category)
    created = updated = 0
    for contact in contacts:
        key = contact['email'].casefold() or 'name:' + contact['name'].casefold()
        identity = hashlib.sha256(('official-staff:'+key).encode()).hexdigest()
        item = next((item for item in existing if item.external_id == identity), None)
        if not item:
            same_name = [entry for entry in existing if entry.title.casefold() == contact['name'].casefold()]
            if len(same_name) == 1:
                item = same_name[0]
                identity = item.external_id
        if not item:
            item = Content(source=source,external_id=identity,category=category,status='review')
            db.session.add(item)
            created += 1
        else:
            updated += 1
        details = '\n'.join(filter(None, [
            'Role: '+', '.join(contact['roles']) if contact['roles'] else '',
            'Department: '+', '.join(contact['departments']) if contact['departments'] else '',
            'Email: '+contact['email'] if contact['email'] else 'Email not published in the official directory.',
            'Also listed as: '+', '.join(contact['aliases']) if len(contact['aliases']) > 1 else '',
        ]))
        retained_email = bool(not contact['email'] and item.description and 'Email: ' in item.description)
        if retained_email:
            details = item.description
        values = normalize_row(dict(type='contact',title=contact['name'],details=details,source_url=URL,
                                    status='official_directory',last_checked=snapshot['last_checked']))
        values['identity'] = identity
        if retained_email:
            values['warnings'] = 'Email missing in latest source; previous contact retained. Verify with the school.'
        item.school_record = item.school_record or SchoolRecord()
        for field, value in values.items():
            setattr(item.school_record, field, value)
        item.title, item.description = contact['name'], details
        item.source_url, item.author, item.imported_at = URL, 'Hillcrest official staff directory', utcnow()
        item.verified = True
        item.status = 'published' if publish else 'review'
    db.session.commit()
    return created, updated


def register_staff_cli(app):
    @app.cli.command('sync-staff-directory')
    @click.option('--publish', is_flag=True, help='Publish the official public contacts.')
    @click.option('--dry-run', is_flag=True)
    def sync_staff_directory(publish, dry_run):
        """Fetch every official staff directory page, then import its public contacts."""
        try:
            snapshot = collect()
            click.echo(f"{len(snapshot['contacts'])} unique contacts from {snapshot['pages']} pages.")
            if dry_run:
                return
            created, updated = import_contacts(snapshot, publish=publish)
            target = Path(app.root_path).parent / 'data' / 'staff_contacts.json'
            target.parent.mkdir(exist_ok=True)
            temp = target.with_suffix('.tmp')
            temp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding='utf-8')
            temp.replace(target)
            click.echo(f'Created {created}; refreshed {updated}.')
        except (requests.RequestException, ValueError) as error:
            db.session.rollback()
            raise click.ClickException(str(error)) from error
