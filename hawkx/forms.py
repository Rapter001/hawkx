from urllib.parse import urlsplit
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, TextAreaField, SelectField, BooleanField, DateField, SubmitField
from wtforms.validators import DataRequired, Length, Optional, ValidationError, Email
from wtforms.fields import EmailField


def safe_url(form, field):
    if not field.data:
        return
    url = urlsplit(field.data)
    if url.scheme != 'https' or not url.hostname or url.username or url.password:
        raise ValidationError('Use a complete HTTPS URL.')


class LoginForm(FlaskForm):
    email = StringField('Email address', validators=[DataRequired(), Length(max=254)])
    password = PasswordField('Password', validators=[DataRequired(), Length(max=512)])
    submit = SubmitField('Sign in')


class ContentForm(FlaskForm):
    title = StringField('Title', validators=[DataRequired(), Length(max=240)])
    description = TextAreaField('Description', validators=[DataRequired(), Length(max=30000)])
    category_id = SelectField('Category', coerce=int, validators=[DataRequired()])
    status = SelectField('Publishing status', choices=[('draft', 'Draft'), ('review', 'Needs review'), ('published', 'Published')])
    author = StringField('Author', validators=[DataRequired(), Length(max=120)], default='Hillcrest editorial team')
    source_url = StringField('Original source URL', validators=[Optional(), Length(max=2048), safe_url])
    image_url = StringField('Image URL', validators=[Optional(), Length(max=2048), safe_url])
    starts_on = DateField('Start date', validators=[Optional()])
    ends_on = DateField('End date (inclusive)', validators=[Optional()])
    time_label = StringField('Time (America/New_York)', validators=[Optional(), Length(max=120)])
    location = StringField('Location', validators=[Optional(), Length(max=240)])
    verified = BooleanField('I verified the source and its applicability to Hillcrest')
    important = BooleanField('Feature as an important announcement / TV notice')
    submit = SubmitField('Save information')

    def validate_ends_on(self, field):
        if field.data and not self.starts_on.data:
            raise ValidationError('A start date is required.')
        if field.data and self.starts_on.data and field.data < self.starts_on.data:
            raise ValidationError('End date must be on or after the start date.')


class CategoryForm(FlaskForm):
    name = StringField('Category name', validators=[DataRequired(), Length(max=80)])
    slug = StringField('URL name (lowercase letters and hyphens)', validators=[DataRequired(), Length(max=80)])
    submit = SubmitField('Save category')


class ActionForm(FlaskForm):
    submit = SubmitField('Confirm')


class EmailSignupForm(FlaskForm):
    email = EmailField('Your email address', filters=[lambda value: value.strip().lower() if value else value],
                       validators=[DataRequired(), Length(max=254), Email(check_deliverability=False)])
    consent = BooleanField('I want to join the HAWK X email list for Hillcrest school updates.', validators=[DataRequired(message='Please confirm that you want to join the email list.')])
    submit = SubmitField('Join the email list')


class LiveAnnouncementForm(FlaskForm):
    message = TextAreaField('Announcement', filters=[lambda value: value.strip() if value else value],
                            validators=[DataRequired(), Length(max=300)], render_kw={'maxlength': 300, 'rows': 3})
    expiry_mode = SelectField('Clear announcement', choices=[('manual', 'Keep live until cleared'), ('scheduled', 'At a specific date and time')], default='manual')
    clear_date = DateField('Clear on', validators=[Optional()])
    clear_hour = SelectField('Hour', choices=[(str(h), str(h)) for h in range(1, 13)], default='12')
    clear_minute = SelectField('Minute', choices=[(str(m), f'{m:02d}') for m in range(60)], default='0')
    clear_period = SelectField('AM / PM', choices=[('AM', 'AM'), ('PM', 'PM')], default='PM')
    submit = SubmitField('Publish to all TV screens')

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators)
        if self.expiry_mode.data != 'scheduled':
            return valid
        if not self.clear_date.data:
            if not self.clear_date.errors:
                self.clear_date.errors.append('Choose a clearing date.')
            return False
        if not valid:
            return False
        from datetime import datetime, time, timezone
        from zoneinfo import ZoneInfo
        hour = int(self.clear_hour.data) % 12 + (12 if self.clear_period.data == 'PM' else 0)
        local = datetime.combine(self.clear_date.data, time(hour, int(self.clear_minute.data)))
        zone = ZoneInfo('America/New_York')
        candidates = {local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
                      for fold in (0, 1)
                      if local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == local}
        if len(candidates) != 1:
            self.clear_date.errors.append('That time is skipped or repeated by daylight saving time. Choose another time.')
            return False
        self.expires_utc = candidates.pop()
        if self.expires_utc <= datetime.now(timezone.utc):
            self.clear_date.errors.append('Choose a future date and time.')
            return False
        return True
