from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from .extensions import db, limiter
from .models import EmailSubscriber
from .forms import EmailSignupForm, ActionForm
from .admin import admin_required

newsletter = Blueprint('newsletter', __name__)


@newsletter.route('/email-list', methods=['GET', 'POST'])
@limiter.limit('5 per minute', methods=['POST'])
@limiter.limit('20 per hour', methods=['POST'])
def signup():
    form = EmailSignupForm()
    if form.validate_on_submit():
        try:
            if not db.session.scalar(select(EmailSubscriber.id).where(EmailSubscriber.email == form.email.data)):
                db.session.add(EmailSubscriber(email=form.email.data))
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    # A concurrent signup may have inserted the same address.
                    if not db.session.scalar(select(EmailSubscriber.id).where(EmailSubscriber.email == form.email.data)):
                        raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.warning('Email signup could not be saved')
            flash('We could not save your signup. Please try again shortly.', 'error')
            return render_template('email_signup.html', form=form), 503
        # Identical message for new and existing addresses; no membership lookup.
        flash('Thank you! Your email is on the list for Hillcrest school updates.', 'success')
        return redirect(url_for('newsletter.signup'), code=303)
    return render_template('email_signup.html', form=form), 400 if request.method == 'POST' else 200


@newsletter.get('/admin/email-list')
@admin_required
def subscribers():
    page = db.paginate(select(EmailSubscriber).order_by(EmailSubscriber.joined_at.desc(), EmailSubscriber.id.desc()),
                       page=request.args.get('page', 1, type=int), per_page=25, error_out=False)
    return render_template('admin/subscribers.html', page=page, form=ActionForm())


@newsletter.post('/admin/email-list/<int:subscriber_id>/remove')
@admin_required
def remove(subscriber_id):
    form = ActionForm()
    if not form.validate_on_submit():
        return 'Invalid form.', 400
    db.session.delete(db.get_or_404(EmailSubscriber, subscriber_id))
    db.session.commit()
    flash('Email removed from the list.', 'success')
    return redirect(url_for('newsletter.subscribers'), code=303)
