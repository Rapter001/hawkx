"""Email subscribers and portable source URL uniqueness.

Revision ID: 7c230a
Revises: 5e9de65134c8
"""
import hashlib
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMTEXT

revision = '7c230a'
down_revision = '5e9de65134c8'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    op.add_column('source', sa.Column('url_digest', sa.String(64), nullable=True))
    source = sa.table('source', sa.column('id', sa.Integer), sa.column('url', sa.String), sa.column('url_digest', sa.String))
    for row in bind.execute(sa.select(source.c.id, source.c.url)).mappings():
        bind.execute(source.update().where(source.c.id == row['id']).values(url_digest=hashlib.sha256(row['url'].encode('utf-8')).hexdigest()))
    uniques = sa.inspect(bind).get_unique_constraints('source')
    with op.batch_alter_table('source', naming_convention={'uq': 'uq_%(table_name)s_%(column_0_name)s'}) as batch:
        for constraint in uniques:
            if constraint['column_names'] == ['url']:
                batch.drop_constraint(constraint['name'] or 'uq_source_url', type_='unique')
        batch.alter_column('url_digest', existing_type=sa.String(64), nullable=False)
        batch.create_unique_constraint('uq_source_url_digest', ['url_digest'])
    op.create_table('email_subscriber',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('email', sa.String(254), nullable=False),
        sa.Column('joined_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('consent_version', sa.String(40), nullable=False),
        sa.UniqueConstraint('email', name='uq_email_subscriber_email'))
    if bind.dialect.name == 'mysql':
        for table, column in [('content', 'description'), ('school_record', 'details'), ('school_record', 'warnings')]:
            op.alter_column(table, column, existing_type=sa.Text(), type_=MEDIUMTEXT(), existing_nullable=False)


def downgrade():
    op.drop_table('email_subscriber')
    with op.batch_alter_table('source') as batch:
        batch.drop_constraint('uq_source_url_digest', type_='unique')
        batch.drop_column('url_digest')
        if op.get_bind().dialect.name != 'mysql':
            batch.create_unique_constraint('uq_source_url', ['url'])
