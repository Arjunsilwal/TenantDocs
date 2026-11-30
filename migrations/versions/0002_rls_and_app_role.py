"""app database role and row-level security on documents and chunks

Revision ID: 0002
Revises: 0001
"""
from alembic import op

from app.config import settings

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ROLE = "tenantdocs_app"
RLS_TABLES = ("documents", "chunks")
# NULLIF + missing_ok: with no tenant set the expression is NULL, so no row matches
# (default deny) instead of raising an error.
POLICY_EXPR = "project_id = NULLIF(current_setting('app.project_id', true), '')::int"


def upgrade() -> None:
    password = settings.app_db_password.replace("'", "''")
    # Plain, non-superuser, no BYPASSRLS: the API connects as this role.
    op.execute(f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE
                    PASSWORD '{password}';
            ELSE
                ALTER ROLE {ROLE} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{password}';
            END IF;
        END $$;
    """)
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {ROLE}")
    op.execute("REVOKE ALL ON alembic_version FROM " + ROLE)

    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # FORCE: the table owner is subject to the policy too.
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        # USING covers reads/updates/deletes; with no WITH CHECK it also checks inserts.
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({POLICY_EXPR}) WITH CHECK ({POLICY_EXPR})"
        )


def downgrade() -> None:
    for table in RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute(f"DROP OWNED BY {ROLE}")
    op.execute(f"DROP ROLE IF EXISTS {ROLE}")
