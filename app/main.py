import logging
import os

from .observability import RequestLogMiddleware, is_production, setup as setup_observability

setup_observability()  # before the routers import, so their start-up warnings are logged

from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from .database import store  # noqa: E402
from .http_guard import HttpGuardMiddleware  # noqa: E402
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
    notifications,
    members,
    payouts,
    public,
    public_dues,
    reports,
    roles,
    tasks,
    team,
    verification,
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


# The full list of API addresses helps attackers more than visitors, so production hides it unless asked.
_show_docs = not is_production() or os.getenv("SHOW_API_DOCS", "").lower() == "true"
app = FastAPI(
    title=os.getenv("APP_NAME", "Quorum API"),
    lifespan=lifespan,
    docs_url="/docs" if _show_docs else None,
    redoc_url="/redoc" if _show_docs else None,
    openapi_url="/openapi.json" if _show_docs else None,
)


@app.exception_handler(RequestValidationError)
async def explain_bad_input(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """Say what's wrong without repeating what was sent: it may be a password, or a value JSON can't hold."""
    return JSONResponse(
        status_code=422,
        content={"detail": [
            {"loc": list(error["loc"]), "msg": error["msg"].removeprefix("Value error, "), "type": error["type"]} for error in exc.errors()
        ]},
    )


@app.exception_handler(OverflowError)
async def number_too_large(_request: Request, _exc: OverflowError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": "That number is too large."})


frontend_origin = os.getenv("FRONTEND_ORIGIN", "*")
allowed_origins = [frontend_origin] if frontend_origin != "*" else ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,  # sign-in uses a header here, never cookies
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(HttpGuardMiddleware)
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
app.include_router(notifications.router, prefix=api_prefix)
app.include_router(meetings.router, prefix=api_prefix)
app.include_router(budgets.router, prefix=api_prefix)
app.include_router(reports.router, prefix=api_prefix)
app.include_router(payouts.router, prefix=api_prefix)
app.include_router(public.router, prefix=api_prefix)
app.include_router(public_dues.router, prefix=api_prefix)
app.include_router(webhooks.router, prefix=api_prefix)
app.include_router(team.router, prefix=api_prefix)
app.include_router(verification.router, prefix=api_prefix)
app.include_router(verification.team_router, prefix=api_prefix)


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
