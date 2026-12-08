"""Structured school directory; uses existing content publication and UI conventions."""
import csv
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import click
from flask import Blueprint, render_template, request, abort
from sqlalchemy import select, or_, func
from .extensions import db
from .models import Content, SchoolRecord
from .services.school_data import TYPES, DAYS, load_csv, import_records, display_state, valid_web_url

school = Blueprint('school', __name__, url_prefix='/school')
SECTIONS = {slug: (kind,name) for kind,(slug,name) in TYPES.items()}


def records_query():
    return select(SchoolRecord).join(Content).where(Content.status == 'published')


def contact_links(record):
    links = []
    for email in re.findall(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',record.details):
        links.append(('Email',email,'mailto:'+email))
    for label,number in re.findall(r'(Phone|Fax):\s*([()+\d\s-]+)',record.details,re.I):
        number=number.strip().rstrip('.')
        links.append((label,number,'tel:'+re.sub(r'[^+\d]','',number)))
    return links


@school.app_context_processor
def school_context():
    return dict(school_sections=SECTIONS,school_state=display_state,valid_web_url=valid_web_url,contact_links=contact_links)


@school.get('/')
@school.get('/<section>')
def directory(section='all'):
    if section != 'all' and section not in SECTIONS:
        abort(404)
    query = request.args.get('q','').strip()[:200]
    kind = SECTIONS[section][0] if section != 'all' else request.args.get('type','')
    weekday = request.args.get('weekday','')
    subject = request.args.get('subject','')[:240]
    teacher = request.args.get('teacher','')[:120]
    status = request.args.get('status','')
    source_status = request.args.get('source_status','')[:120]
    if (kind and kind not in TYPES) or (weekday and weekday not in DAYS) or status not in ('','upcoming','historical','recurring','unconfirmed','available','cancelled'):
        abort(400,'Invalid school directory filter.')
    stmt = records_query()
    if kind:
        stmt = stmt.where(SchoolRecord.record_type == kind)
    if weekday:
        stmt = stmt.where(SchoolRecord.weekdays.contains(weekday))
    if subject:
        stmt = stmt.where(SchoolRecord.subject == subject)
    if teacher:
        stmt = stmt.where(SchoolRecord.teacher == teacher)
    if source_status:
        stmt = stmt.where(SchoolRecord.source_status == source_status)
    for token in re.findall(r'\w+',query)[:16]:
        pattern = '%'+token+'%'
        stmt = stmt.where(or_(*[column.ilike(pattern) for column in (SchoolRecord.title,SchoolRecord.details,SchoolRecord.teacher,SchoolRecord.subject,SchoolRecord.location,SchoolRecord.weekdays)]))
    today = datetime.now(ZoneInfo('America/New_York')).date()
    rows = db.session.scalars(stmt.order_by(SchoolRecord.title,SchoolRecord.date_or_day)).all()
    if status == 'unconfirmed':
        rows = [r for r in rows if r.warnings or display_state(r,today)=='unconfirmed']
    elif status:
        rows = [r for r in rows if display_state(r,today)==status]
    # Sort known upcoming events before schedules, uncertain dates and historical events.
    priority = {'upcoming':0,'recurring':1,'available':2,'unconfirmed':3,'historical':4,'cancelled':5}
    rows.sort(key=lambda r:(priority[display_state(r,today)],r.starts_on or today,r.title,r.weekdays))
    total = len(rows)
    page = max(1,request.args.get('page',1,type=int))
    pages = max(1,(total+17)//18)
    page = min(page,pages)
    options = db.session.scalars(records_query().where(SchoolRecord.record_type == kind) if kind else records_query()).all()
    args = request.args.to_dict(); args.pop('page',None)
    args.pop('section',None)
    return render_template('school/directory.html',records=rows[(page-1)*18:page*18],section=section,
        section_name=SECTIONS[section][1] if section != 'all' else 'School life, all in one place.',
        query=query,kind=kind,weekday=weekday,subject=subject,teacher=teacher,status=status,source_status=source_status,
        types=TYPES,days=DAYS,subjects=sorted({r.subject for r in options if r.subject}),
        teachers=sorted({r.teacher for r in options if r.teacher}),source_statuses=sorted({r.source_status for r in options if r.source_status}),
        total=total,page=page,pages=pages,paging_args=args)


def register_csv_cli(app):
    @app.cli.command('import-school-data')
    @click.argument('path',type=click.Path(exists=True,dir_okay=False,path_type=Path),required=False,
        default=Path(app.root_path).parent/'hillcrest_school_data.csv')
    @click.option('--publish',is_flag=True,help='Make supplied records visible with their uncertainty labels; does not claim school verification.')
    @click.option('--dry-run',is_flag=True,help='Validate and report without writing to the database.')
    def import_school_data(path,publish,dry_run):
        """Load a UTF-8 CSV into the existing school content database."""
        try:
            result=load_csv(path)
            click.echo(f'{len(result.records)} valid records; {result.duplicates} duplicate rows.')
            for issue in result.issues:
                click.echo(issue)
            if dry_run:
                return
            counts=import_records(result,publish=publish)
            click.echo('; '.join(f'{key}: {value}' for key,value in counts.items()))
        except (OSError,UnicodeError,csv.Error,ValueError) as error:
            db.session.rollback()
            raise click.ClickException(str(error)) from error
