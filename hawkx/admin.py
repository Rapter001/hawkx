import re
from functools import wraps
from flask import Blueprint, render_template, redirect, url_for, flash, abort, request, session
from flask_login import current_user, login_user, logout_user
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash
from .extensions import db, limiter
from .models import Content, CalendarEntry, Category, Source, SyncRun, User, LiveAnnouncement, utcnow
from .forms import LoginForm, ContentForm, CategoryForm, ActionForm, LiveAnnouncementForm

admin = Blueprint('admin', __name__, url_prefix='/admin')
DUMMY_HASH = generate_password_hash('timing-only-not-an-account-password')


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('admin.login_view'))
        if not current_user.is_admin:
            abort(403)
        return fn(*args, **kwargs)
    return wrapped


@admin.route('/login', methods=['GET', 'POST'])
@limiter.limit('5 per minute', methods=['POST'])
@limiter.limit('30 per hour', methods=['POST'])
def login_view():
    form = LoginForm()
    if form.validate_on_submit():
        user = db.session.scalar(select(User).filter_by(email=form.email.data.strip().lower()))
        valid = check_password_hash(user.password_hash if user else DUMMY_HASH, form.password.data)
        if user and valid and user.is_admin:
            session.clear()
            login_user(user)
            session.permanent = True
            return redirect(url_for('admin.dashboard'))
        flash('The email or password is incorrect.', 'error')
    return render_template('admin/login.html', form=form)


@admin.post('/logout')
@admin_required
def logout():
    logout_user()
    session.clear()
    return redirect(url_for('public.home'))


@admin.get('/')
@admin_required
def dashboard():
    status = request.args.get('status', '')
    stmt = select(Content).order_by(Content.updated_at.desc())
    if status in ('draft', 'review', 'published'):
        stmt = stmt.where(Content.status == status)
    page = db.paginate(stmt, page=request.args.get('page', 1, type=int), per_page=20, error_out=False)
    counts = dict(db.session.execute(select(Content.status, func.count(Content.id)).group_by(Content.status)).all())
    return render_template('admin/dashboard.html', page=page, counts=counts, status=status, action=ActionForm())


@admin.route('/live-announcement', methods=['GET', 'POST'])
@admin_required
def live_announcement():
    from datetime import timezone
    from zoneinfo import ZoneInfo
    from .services.live_announcements import current_announcement
    form = LiveAnnouncementForm()
    if form.validate_on_submit():
        db.session.add(LiveAnnouncement(message=form.message.data, author_id=current_user.id,
                                       expires_at=form.expires_utc if form.expiry_mode.data == 'scheduled' else None))
        db.session.commit()
        flash('Announcement published. Connected TV screens update within about 5 seconds.', 'success')
        return redirect(url_for('admin.live_announcement'), code=303)
    announcement = current_announcement()
    expires_local = announcement.expires_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo('America/New_York')) if announcement and announcement.expires_at else None
    return render_template('admin/live_announcement.html', form=form, clear_form=ActionForm(),
                           announcement=announcement, expires_local=expires_local), 400 if request.method == 'POST' else 200


@admin.post('/live-announcement/clear')
@admin_required
def clear_live_announcement():
    if not ActionForm().validate_on_submit():
        abort(400)
    db.session.add(LiveAnnouncement(message='', author_id=current_user.id, expires_at=utcnow()))
    db.session.commit()
    flash('Live announcement cleared from connected TV screens.', 'success')
    return redirect(url_for('admin.live_announcement'), code=303)


@admin.route('/content/new', methods=['GET', 'POST'])
@admin.route('/content/<int:content_id>/edit', methods=['GET', 'POST'])
@admin_required
def edit(content_id=None):
    item = db.get_or_404(Content, content_id) if content_id else Content()
    form = ContentForm(obj=item if content_id else None)
    form.category_id.choices = [(c.id, c.name) for c in db.session.scalars(select(Category).order_by(Category.name))]
    if request.method == 'GET' and item.event:
        for field in ('starts_on', 'ends_on', 'time_label', 'location'):
            getattr(form, field).data = getattr(item.event, field)
    if form.validate_on_submit():
        if item.source_id and form.status.data == 'published' and not form.verified.data:
            form.verified.errors = ['Verify imported information before publishing.']
        else:
            for field in ('title', 'description', 'category_id', 'status', 'author', 'image_url', 'verified', 'important'):
                setattr(item, field, getattr(form, field).data)
            # Preserve import provenance; original URLs are not editable for imported items.
            if not item.source_id:
                item.source_url = form.source_url.data
            if form.starts_on.data:
                if not item.event:
                    item.event = CalendarEntry()
                for field in ('starts_on', 'time_label', 'location'):
                    setattr(item.event, field, getattr(form, field).data)
                item.event.ends_on = form.ends_on.data or form.starts_on.data
            else:
                item.event = None
            db.session.add(item)
            db.session.commit()
            flash('Information saved.', 'success')
            return redirect(url_for('admin.dashboard'))
    return render_template('admin/edit.html', form=form, item=item)


@admin.post('/content/<int:content_id>/<action>')
@admin_required
def content_action(content_id, action):
    item = db.get_or_404(Content, content_id)
    if action == 'delete':
        db.session.delete(item)
    elif action == 'unpublish':
        item.status = 'draft'
    elif action == 'publish':
        if item.source_id and not item.verified:
            flash('Open the item and verify its source before publishing.', 'error')
            return redirect(url_for('admin.edit', content_id=item.id))
        item.status = 'published'
    else:
        abort(404)
    db.session.commit()
    flash('Information updated.', 'success')
    return redirect(url_for('admin.dashboard'))


@admin.route('/categories', methods=['GET', 'POST'])
@admin.route('/categories/<int:category_id>', methods=['GET', 'POST'])
@admin_required
def categories(category_id=None):
    category = db.get_or_404(Category, category_id) if category_id else Category()
    form = CategoryForm(obj=category if category_id else None)
    if form.validate_on_submit():
        if not re.fullmatch(r'[a-z][a-z0-9-]*', form.slug.data):
            form.slug.errors = ['Use lowercase letters, numbers and hyphens.']
        elif category_id and category.slug in CORE_SLUGS and form.slug.data != category.slug:
            form.slug.errors = ['Built-in category URL names are used by imports and cannot change.']
        else:
            category.name, category.slug = form.name.data.strip(), form.slug.data
            db.session.add(category)
            try:
                db.session.commit()
                return redirect(url_for('admin.categories'))
            except IntegrityError:
                db.session.rollback()
                flash('A category already uses this name or URL name.', 'error')
    return render_template('admin/categories.html', form=form, action=ActionForm(), core=CORE_SLUGS)


CORE_SLUGS = {'news','announcements','events','holidays','schedule','sports','spirit','activities','dates','information'}


@admin.post('/categories/<int:category_id>/delete')
@admin_required
def delete_category(category_id):
    category = db.get_or_404(Category, category_id)
    if category.contents or category.slug in CORE_SLUGS:
        flash('Only empty custom categories can be deleted.', 'error')
    else:
        db.session.delete(category)
        db.session.commit()
    return redirect(url_for('admin.categories'))


@admin.get('/imports')
@admin_required
def imports():
    return render_template('admin/imports.html', sources=db.session.scalars(select(Source)).all(),
        runs=db.session.scalars(select(SyncRun).order_by(SyncRun.id.desc()).limit(30)).all(), action=ActionForm())


@admin.post('/imports/<int:source_id>/sync')
@admin_required
@limiter.limit('6 per hour')
def sync(source_id):
    from .services.importer import sync_source
    source = db.get_or_404(Source, source_id)
    if source.kind == 'staff':
        flash('Refresh staff contacts with flask --app wsgi sync-staff-directory --publish.', 'success')
        return redirect(url_for('admin.imports'))
    if source.kind == 'csv':
        flash('Update the CSV with the import-school-data CLI. Website synchronization does not overwrite supplied records.', 'success')
        return redirect(url_for('admin.imports'))
    run = sync_source(source)
    flash(f'Sync {run.status}. {run.count} new or changed items. {run.message or ""}', 'success' if run.status == 'success' else 'error')
    return redirect(url_for('admin.imports'))
