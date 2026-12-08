import os
import secrets
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import click
from dotenv import load_dotenv
from flask import Flask, render_template
from sqlalchemy import select
from .extensions import db, migrate, login, csrf, limiter


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    production = os.getenv('APP_ENV') == 'production'
    from .database import database_url
    secret = os.getenv('SECRET_KEY')
    if production and (not secret or len(secret) < 32 or secret.startswith('replace-')):
        raise RuntimeError('Production requires a random SECRET_KEY of at least 32 characters.')
    # SQLite is permitted only through explicit isolated test configuration.
    database = (test_config or {}).get('SQLALCHEMY_DATABASE_URI') if (test_config or {}).get('TESTING') else None
    database = database or database_url()
    storage = os.getenv('RATELIMIT_STORAGE_URI', 'memory://')
    if production and storage == 'memory://':
        raise RuntimeError('Production requires shared rate-limit storage (Redis).')
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    if not secret:
        keyfile = Path(app.instance_path) / '.secret'
        if not keyfile.exists():
            keyfile.write_text(secrets.token_hex(32))
        secret = keyfile.read_text().strip()
    app.config.update(SECRET_KEY=secret, SQLALCHEMY_DATABASE_URI=database,
        SQLALCHEMY_TRACK_MODIFICATIONS=False, SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=production,
        REMEMBER_COOKIE_SECURE=production, REMEMBER_COOKIE_HTTPONLY=True,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=1024*1024,
        RATELIMIT_STORAGE_URI=storage,
        GEMINI_API_KEY=os.getenv('GEMINI_API_KEY', ''),
        GEMINI_FREE_TIER_CONFIRMED=os.getenv('GEMINI_FREE_TIER_CONFIRMED', '').lower() == 'true',
        TRUSTED_HOSTS=[h.strip() for h in os.getenv('TRUSTED_HOSTS', 'localhost,127.0.0.1').split(',')])
    if test_config:
        app.config.update(test_config)
    if not app.config.get('TESTING') or str(database).startswith('mysql'):
        options = {'pool_pre_ping': True, 'pool_recycle': 280}
        if os.getenv('MYSQL_SSL_CA'):
            options['connect_args'] = {'ssl_ca': os.environ['MYSQL_SSL_CA'], 'ssl_verify_cert': True, 'ssl_verify_identity': True}
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = options
    db.init_app(app)
    migrate.init_app(app, db)
    login.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    from .services.gemini_search import GeminiSearch
    app.extensions['gemini_search'] = GeminiSearch(app.config['RATELIMIT_STORAGE_URI'])
    login.login_view = 'admin.login_view'
    from .models import User, Category
    from .routes import public
    from .admin import admin
    from .school import school, register_csv_cli
    app.register_blueprint(public)
    app.register_blueprint(admin)
    app.register_blueprint(school)
    from .newsletter import newsletter
    app.register_blueprint(newsletter)
    register_csv_cli(app)
    from .services.staff_directory import register_staff_cli
    register_staff_cli(app)

    @login.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id)) if user_id.isdigit() else None

    @app.context_processor
    def context():
        return dict(categories=db.session.scalars(select(Category).order_by(Category.id)).all(),
                    today=datetime.now(ZoneInfo('America/New_York')).date())

    @app.after_request
    def security(response):
        response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' https:; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        if production:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        from flask import request
        if request.path.startswith('/admin'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    for code in (400, 403, 404, 429, 500):
        app.register_error_handler(code, lambda error: (render_template('error.html', error=error), error.code))
    from werkzeug.exceptions import SecurityError

    @app.errorhandler(SecurityError)
    def untrusted_host(error):
        # An untrusted Host has no URL adapter; do not render links via url_for.
        return 'Bad Request: untrusted host.', 400

    @app.cli.command('setup')
    def setup():
        """Create categories and the allowlisted official import sources after migration."""
        from .services.importer import setup_sources
        names = ['News', 'Announcements', 'Events', 'Holidays & days off', 'Schedule changes', 'Sports', 'Spirit weeks', 'Activities', 'Important dates', 'School information']
        slugs = ['news', 'announcements', 'events', 'holidays', 'schedule', 'sports', 'spirit', 'activities', 'dates', 'information']
        for name, slug in zip(names, slugs):
            if not db.session.scalar(select(Category).filter_by(slug=slug)):
                db.session.add(Category(name=name, slug=slug))
        setup_sources()
        db.session.commit()
        click.echo('Categories and official sources are ready. Run sync to import drafts for review.')

    @app.cli.command('create-admin')
    @click.option('--email', prompt=True)
    @click.password_option(confirmation_prompt=True)
    def create_admin(email, password):
        email = email.strip().lower()
        if len(password) < 12 or '@' not in email or len(email) > 254:
            raise click.ClickException('Use a valid email and a password of at least 12 characters.')
        if db.session.scalar(select(User).filter_by(email=email)):
            raise click.ClickException('User already exists.')
        user = User(email=email, is_admin=True)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo('Administrator created.')

    @app.cli.command('sync')
    def sync():
        """Fetch official sources. New and changed entries require administrator review."""
        from .models import Source
        from .services.importer import sync_source
        failed = False
        for source in db.session.scalars(select(Source).where(Source.kind.notin_(['csv', 'staff']))).all():
            run = sync_source(source)
            click.echo(f'{source.name}: {run.status}; {run.count} changed; {run.message or ""}')
            failed |= run.status == 'failed'
        if failed:
            raise click.ClickException('Some sources failed; see synchronization history.')
    return app
