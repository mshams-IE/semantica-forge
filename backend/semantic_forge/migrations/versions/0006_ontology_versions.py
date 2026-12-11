"""ontology versions

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-11 21:30:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'ontology_versions',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('ontology', sa.String(length=120), nullable=False),
        sa.Column('version', sa.String(length=40), nullable=False),
        sa.Column('model_id', sa.String(length=200), nullable=True),
        sa.Column('schema_yaml', sa.Text(), nullable=False),
        sa.Column('mapping_yaml', sa.Text(), nullable=True),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('source', sa.String(length=40), nullable=False),
        sa.Column('notes', sa.Text(), nullable=False),
        sa.Column('created_by', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('published_by', sa.String(length=200), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ontology_versions_ontology', 'ontology_versions', ['ontology'])


def downgrade() -> None:
    op.drop_index('ix_ontology_versions_ontology', table_name='ontology_versions')
    op.drop_table('ontology_versions')
