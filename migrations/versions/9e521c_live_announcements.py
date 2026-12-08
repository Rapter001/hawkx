"""Shared live TV announcements.

Revision ID: 9e521c
Revises: 8d410b
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import DATETIME

revision = '9e521c'
down_revision = '8d410b'
branch_labels = None
depends_on = None


def upgrade():
    timestamp = sa.DateTime(timezone=True).with_variant(DATETIME(fsp=6), 'mysql')
    op.create_table('live_announcement',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('message', sa.String(300), nullable=False),
        sa.Column('created_at', timestamp, nullable=False),
        sa.Column('expires_at', timestamp, nullable=True),
        sa.Column('author_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False))


def downgrade():
    op.drop_table('live_announcement')
