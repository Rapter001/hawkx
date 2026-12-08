"""PostgreSQL full-text search GIN index.

Revision ID: 20b9a7
Revises: 19af844a0f56
"""
from alembic import op

revision = '20b9a7'
down_revision = '19af844a0f56'
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("CREATE INDEX ix_content_search ON content USING gin (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(description, '')))")


def downgrade():
    if op.get_bind().dialect.name == 'postgresql':
        op.drop_index('ix_content_search', table_name='content')
