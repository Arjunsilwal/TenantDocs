from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


# The API's engine: connects as the restricted app role, so row-level security applies.
engine = create_engine(settings.app_database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

# Owner engine: bypasses RLS. Only for migrations, tests and maintenance scripts, never
# for serving requests.
owner_engine = create_engine(settings.database_url, pool_pre_ping=True)
OwnerSessionLocal = sessionmaker(bind=owner_engine, expire_on_commit=False)


def get_db():
    """FastAPI dependency: one session per request, for tables without RLS (auth data)."""
    with SessionLocal() as session:
        yield session


@contextmanager
def tenant_session(project_id: int) -> Iterator[Session]:
    """A session whose every transaction is scoped to one project.

    Runs `set_config('app.project_id', ..., true)` (the same as SET LOCAL) at the start of
    each transaction, so the setting dies with the transaction and can never stay attached
    to a pooled connection. The listener re-applies it if the session commits and begins
    a new transaction. Commits on success, rolls back on error.
    """
    pid = str(int(project_id))  # int() guarantees a plain number
    session = SessionLocal()

    @event.listens_for(session, "after_begin")
    def _set_tenant(sess, transaction, connection):
        connection.execute(text("SELECT set_config('app.project_id', :p, true)"), {"p": pid})

    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
