"""Test setup.

Tests run against a separate ``<database>_test`` database on the same
Postgres server, so they never touch real monitoring data. The switch has
to happen here, before anything imports ``app.db``.
"""

import os

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

_base_url = make_url(
    os.environ.get("DATABASE_URL", "postgresql+psycopg://uptime:uptime@db:5432/uptime")
)
_test_url = _base_url.set(database=f"{_base_url.database}_test")

_admin_engine = create_engine(_base_url, isolation_level="AUTOCOMMIT")
with _admin_engine.connect() as _connection:
    _exists = _connection.execute(
        text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": _test_url.database}
    ).scalar()
    if not _exists:
        _connection.execute(text(f'CREATE DATABASE "{_test_url.database}"'))
_admin_engine.dispose()

os.environ["DATABASE_URL"] = _test_url.render_as_string(hide_password=False)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402, F401
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _clean_tables(_schema):
    yield
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE monitors, checks, outages RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def queued_checks(monkeypatch):
    """Capture checks the API queues instead of sending them to Redis.

    Without this, tests would hand real tasks to a running worker. The list
    holds the monitor ids queued during the test.
    """
    from app.routers import monitors

    queued: list[int] = []

    def fake_enqueue(monitor_id: int) -> bool:
        queued.append(monitor_id)
        return True

    monkeypatch.setattr(monitors, "_enqueue_check", fake_enqueue)
    return queued


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
