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
