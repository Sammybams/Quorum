"""Shared test setup.

Every test runs against an in-memory MongoDB (mongomock), with no network access and none of
the developer's .env settings, so it behaves the same locally and in CI. The database, rate-limit
counters and environment are reset around each test.

Set QUORUM_TEST_MONGODB_URI (e.g. mongodb://localhost:27017) to run the same tests against a real
MongoDB server instead; CI does both. The tests use (and wipe) databases prefixed "quorum_test".
"""

import os

_STRIP_PREFIXES = ("AI_", "ANTHROPIC_", "OPENAI_", "XAI_", "GEMINI_", "SMTP_", "BREVO_", "EMAIL_", "GOOGLE_", "FIREFLIES_", "SENTRY_", "INTERNAL_PROXY")
for _key in list(os.environ):
    if _key.startswith(_STRIP_PREFIXES):
        del os.environ[_key]
_REAL_MONGODB = os.environ.get("QUORUM_TEST_MONGODB_URI", "").strip()
os.environ["MONGODB_CONNECTION_STRING"] = _REAL_MONGODB or "mongodb://mock"
os.environ["MONGODB_DATABASE_PREFIX"] = "quorum_test"
os.environ.pop("MONGODB_URL", None)
os.environ.pop("MONGODB_DATABASE", None)
os.environ["PAYSTACK_SECRET_KEY"] = "sk_test_x"
os.environ["SENTRY_AGENT_HINTS"] = "0"
os.environ.setdefault("APP_SECRET", "unit-tests-only-not-a-real-secret")

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *args, **kwargs: None  # never pick up a local .env

if not _REAL_MONGODB:
    import mongomock
    import pymongo

    pymongo.MongoClient = mongomock.MongoClient

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import jobs, rate_limit, two_step  # noqa: E402
from app.database import store  # noqa: E402
from app.main import app  # noqa: E402
from tests.helpers import Clock, clock  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_state():
    saved_env = dict(os.environ)
    store.delete_all_collections()
    rate_limit.reset()
    clock.now = Clock.now
    two_step.time = clock
    jobs.INLINE = True  # background jobs finish before the request returns (see test_ai_jobs.py)
    yield
    os.environ.clear()
    os.environ.update(saved_env)


@pytest.fixture
def payments_closed(monkeypatch):
    """The pilot: nobody has to use two-step sign-in, so owners can be added without a code."""
    monkeypatch.delenv("PAYSTACK_SECRET_KEY")


@pytest.fixture
def client():
    return TestClient(app)
