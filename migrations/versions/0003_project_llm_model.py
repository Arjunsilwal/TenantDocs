"""Per-company LLM model choice

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("llm_model", sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "llm_model")
