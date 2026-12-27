import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import db


@pytest.fixture(autouse=True)
def database():
    """Every test starts with an empty database.

    By default that is a throwaway in-memory SQLite database, so nothing touches a real file or server.
    Set TEST_DATABASE_URL (for example postgresql+psycopg://user@localhost/coach) to run the same tests on Postgres.
    """
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        engine = create_engine(url)
        db.Base.metadata.drop_all(engine)
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    db.set_engine(engine)
    yield engine
    engine.dispose()
