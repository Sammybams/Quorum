import logging
import os

from .observability import RequestLogMiddleware, setup as setup_observability

setup_observability()  # before the routers import, so their start-up warnings are logged

from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from .database import store  # noqa: E402
from .jobs import drain as drain_jobs  # noqa: E402
from .routers import (  # noqa: E402
    announcements,
    auth,
    budgets,
    campaigns,
    dues,
    events,
    health,
    integrations,
    invitations,
    links,
    meetings,
    members,
    payouts,
    public,
    public_dues,
    reports,
    roles,
    tasks,
    webhooks,
    workspaces,
)
from .services.google import encrypt_stored_google_tokens  # noqa: E402

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        encrypt_stored_google_tokens(store)
    except Exception:
        logger.exception("Could not encrypt stored Google tokens; will try again on the next start")
    yield
    # Give in-flight AI drafts a chance to land before a deploy replaces this process.
    drain_jobs(timeout=float(os.getenv("AI_JOB_SHUTDOWN_WAIT_SECONDS", "25")))


app = FastAPI(title=os.getenv("APP_NAME", "Quorum API"), lifespan=lifespan)

frontend_origin = os.getenv("FRONTEND_ORIGIN", "*")
allowed_origins = [frontend_origin] if frontend_origin != "*" else ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestLogMiddleware)


api_prefix = os.getenv("API_PREFIX", "/api/v1")

app.include_router(health.router, prefix=api_prefix)
app.include_router(workspaces.router, prefix=api_prefix)
app.include_router(auth.router, prefix=api_prefix)
app.include_router(members.router, prefix=api_prefix)
app.include_router(roles.router, prefix=api_prefix)
app.include_router(invitations.router, prefix=api_prefix)
app.include_router(invitations.public_router, prefix=api_prefix)
app.include_router(integrations.router, prefix=api_prefix)
app.include_router(integrations.callback_router, prefix=api_prefix)
app.include_router(dues.router, prefix=api_prefix)
app.include_router(dues.payments_router, prefix=api_prefix)
app.include_router(events.router, prefix=api_prefix)
app.include_router(campaigns.router, prefix=api_prefix)
app.include_router(links.router, prefix=api_prefix)
app.include_router(announcements.router, prefix=api_prefix)
app.include_router(tasks.router, prefix=api_prefix)
app.include_router(meetings.router, prefix=api_prefix)
app.include_router(budgets.router, prefix=api_prefix)
app.include_router(reports.router, prefix=api_prefix)
app.include_router(payouts.router, prefix=api_prefix)
app.include_router(public.router, prefix=api_prefix)
app.include_router(public_dues.router, prefix=api_prefix)
app.include_router(webhooks.router, prefix=api_prefix)


@app.get("/")
def root():
    return {
        "name": os.getenv("APP_NAME", "Quorum API"),
        "project": "Quorum",
        "description": "Multi-tenant platform for student-body operations.",
        "api_prefix": api_prefix,
        "docs": app.docs_url,
        "openapi": app.openapi_url,
    }
