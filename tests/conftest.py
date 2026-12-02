"""Shared test setup.

Every test runs against an in-memory MongoDB (mongomock), with no network access and none of
the developer's .env settings, so it behaves the same locally and in CI. The database, rate-limit
counters and environment are reset around each test.
"""

import os

_STRIP_PREFIXES = ("AI_", "ANTHROPIC_", "OPENAI_", "XAI_", "SMTP_", "GOOGLE_", "FIREFLIES_", "SENTRY_", "INTERNAL_PROXY")
for _key in list(os.environ):
    if _key.startswith(_STRIP_PREFIXES):
        del os.environ[_key]
os.environ["MONGODB_CONNECTION_STRING"] = "mongodb://mock"
os.environ["PAYSTACK_SECRET_KEY"] = "sk_test_x"
os.environ.setdefault("APP_SECRET", "test-secret-not-for-production-0123456789abcdef")

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *args, **kwargs: None  # never pick up a local .env

import mongomock  # noqa: E402
import pymongo  # noqa: E402

pymongo.MongoClient = mongomock.MongoClient

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import rate_limit  # noqa: E402
from app.database import store  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_state():
    saved_env = dict(os.environ)
    store.delete_all_collections()
    rate_limit.reset()
    yield
    os.environ.clear()
    os.environ.update(saved_env)


@pytest.fixture
def client():
    return TestClient(app)
