"""Demo backend for the guide's screenshots: in-memory database, pretend payment provider, no real settings."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
for key in list(os.environ):
    if key.startswith(("AI_", "ANTHROPIC_", "OPENAI_", "XAI_", "GEMINI_", "SMTP_", "BREVO_", "EMAIL_", "GOOGLE_", "FIREFLIES_", "SENTRY_", "MONGODB", "PAYSTACK")):
        del os.environ[key]
os.environ.update(
    PAYSTACK_SECRET_KEY="pretend",
    GOOGLE_CLIENT_ID="pretend",
    GOOGLE_CLIENT_SECRET="pretend",
    GOOGLE_OAUTH_REDIRECT_URI="http://localhost:8012/pretend",
    APP_URL="http://localhost:3012",
    MONGODB_CONNECTION_STRING="mongodb://mock",
    MONGODB_DATABASE_PREFIX="help_screenshots",
    APP_SECRET="screenshots-only-not-a-real-secret",
)

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *args, **kwargs: None

import mongomock  # noqa: E402
import pymongo  # noqa: E402

pymongo.MongoClient = mongomock.MongoClient

import uvicorn  # noqa: E402

from app import payments, rbac, two_step  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import integrations, payouts  # noqa: E402

rbac.DEMO_BLOCKED.clear()  # the pictures show things the public demo switches off
if "--as-demo" not in sys.argv:
    integrations._in_demo = lambda membership: False
payments.resolve_account_name = lambda bank_code, account_number: "ENGINEERING FACULTY COUNCIL"
payments.create_subaccount = lambda **kwargs: "ACCT_demo"
payments.list_banks = lambda: [{"id": 1, "name": "Guaranty Trust Bank", "code": "058"}, {"id": 2, "name": "Zenith Bank", "code": "057"}]
payouts.verify_password = lambda password, stored: True  # the demo owner has no password
two_step.require_set_up = two_step.confirm = lambda *args: None  # or a phone

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8012, log_level="warning")
