"""governance checks

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-11 22:30:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'governance_checks',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('target', sa.String(length=200), nullable=False),
        sa.Column('revision', sa.String(length=80), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('summary', sa.JSON(), nullable=False),
        sa.Column('results', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_governance_checks_kind', 'governance_checks', ['kind'])
    op.create_index('ix_governance_checks_target', 'governance_checks', ['target'])
    op.create_index('ix_governance_checks_created_at', 'governance_checks', ['created_at'])


def downgrade() -> None:
    op.drop_table('governance_checks')
