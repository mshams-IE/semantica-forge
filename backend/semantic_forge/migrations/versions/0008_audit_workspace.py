"""audit events record the workspace they came from

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12 14:30:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('audit_events') as batch:
        batch.add_column(sa.Column('workspace', sa.String(length=20), nullable=False, server_default='live'))
        batch.create_index('ix_audit_events_workspace', ['workspace'])


def downgrade() -> None:
    with op.batch_alter_table('audit_events') as batch:
        batch.drop_index('ix_audit_events_workspace')
        batch.drop_column('workspace')
