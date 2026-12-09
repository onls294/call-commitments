"""Tests that touch Postgres run against the Neon branch `tests` (TEST_DATABASE_URL in .env.test), never production."""
import os
from pathlib import Path

import pytest
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
TEST_URL = os.environ.get("TEST_DATABASE_URL") or dotenv_values(ROOT / ".env.test").get("TEST_DATABASE_URL")

import app.db  # noqa: E402  (loads .env/.env.local, so DATABASE_URL here is the production one)

PRODUCTION_URL = os.environ.get("DATABASE_URL")
TABLES = "commitments, reviews, drafts, runs, jobs, utterances, calls"


@pytest.fixture(scope="session")
def test_db_url():
    if not TEST_URL:
        pytest.skip("TEST_DATABASE_URL not set: database tests skipped")
    assert TEST_URL != PRODUCTION_URL, "refusing to run tests against the production database"
    from scripts.migrate import migrate
    migrate(TEST_URL)
    return TEST_URL


@pytest.fixture
def db(test_db_url, monkeypatch):
    """Empty tables, and every app.db.connect() in this test points at the test branch."""
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    with app.db.connect(test_db_url, autocommit=True) as conn:
        conn.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")
    return test_db_url


@pytest.fixture
def conn(db):
    with app.db.connect(db, autocommit=True) as c:
        yield c
