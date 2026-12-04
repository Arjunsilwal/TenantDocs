"""Bring-your-own LLM provider and encrypted API key per company

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("llm_provider", sa.String(20), nullable=True))
    op.add_column("projects", sa.Column("llm_api_key_encrypted", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ck_projects_llm_provider",
        "projects",
        "llm_provider IS NULL OR llm_provider IN ('anthropic', 'openai', 'gemini')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_projects_llm_provider", "projects")
    op.drop_column("projects", "llm_api_key_encrypted")
    op.drop_column("projects", "llm_provider")
