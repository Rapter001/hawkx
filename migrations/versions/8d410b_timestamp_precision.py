"""Preserve timestamp microseconds on MySQL.

Revision ID: 8d410b
Revises: 7c230a
"""
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME

revision = '8d410b'
down_revision = '7c230a'
branch_labels = None
depends_on = None

FIELDS = [('content', 'published_at', False), ('content', 'updated_at', False),
          ('content', 'imported_at', True), ('sync_run', 'started_at', False),
          ('sync_run', 'finished_at', True), ('school_record', 'updated_at', False),
          ('email_subscriber', 'joined_at', False)]


def upgrade():
    if op.get_bind().dialect.name == 'mysql':
        for table, column, nullable in FIELDS:
            op.alter_column(table, column, existing_type=DATETIME(), type_=DATETIME(fsp=6), existing_nullable=nullable)


def downgrade():
    if op.get_bind().dialect.name == 'mysql':
        for table, column, nullable in FIELDS:
            op.alter_column(table, column, existing_type=DATETIME(fsp=6), type_=DATETIME(), existing_nullable=nullable)
