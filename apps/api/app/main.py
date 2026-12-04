import json

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.routers import (
    admin,
    admin_billing,
    admin_newsletter,
    admin_ticketing,
    analytics,
    appeals,
    auth,
    billing,
    community,
    config,
    directory,
    discover,
    engagement,
    events,
    geo,
    me,
    media,
    moderation,
    notifications,
    organizer,
    owner,
    tickets,
    translations,
    trust,
)
from app.services import email as mail

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="Hamkhuneh API",
        version="0.1.0",
        docs_url="/api/docs" if s.is_dev else None,
        openapi_url="/api/openapi.json" if s.is_dev else None,
    )

    @app.middleware("http")
    async def origin_check(request: Request, call_next):
        # Session cookies are SameSite=Lax; this also refuses cross-site writes from browsers that send Origin.
        origin = request.headers.get("origin")
        if request.method in UNSAFE and origin and origin not in s.allowed_origins:
            return JSONResponse({"detail": {"code": "bad_origin", "message": "Cross-site request refused."}}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError):
        errors = exc.errors()
        first = errors[0] if errors else {}
        loc = first.get("loc", ())
        field = str(loc[-1]) if loc else ""
        return JSONResponse(
            {
                "detail": {
                    "code": "invalid_input",
                    "message": "Check the highlighted field.",
                    "field": field,
                    "errors": [{"field": str(e["loc"][-1]) if e.get("loc") else "", "type": e.get("type")} for e in errors],
                }
            },
            status_code=422,
        )

    api = APIRouter(prefix="/api")
    for r in (
        auth.router,
        me.router,
        admin.router,
        geo.public,
        geo.admin,
        config.public,
        config.admin,
        media.router,
        moderation.router,
        notifications.router,
        discover.public,
        discover.admin,
        directory.public,
        directory.admin,
        owner.router,
        owner.admin,
        events.public,
        events.admin,
        organizer.router,
        appeals.router,
        trust.router,
        translations.router,
        billing.router,
        billing.public,
        admin_billing.router,
        tickets.public,
        tickets.router,
        admin_ticketing.router,
        engagement.router,
        community.router,
        community.admin,
        admin_newsletter.router,
        analytics.me,
        analytics.admin,
    ):
        api.include_router(r)

    @api.get("/health")
    async def health():
        return {"status": "ok"}

    if s.is_dev:
        dev = APIRouter(prefix="/dev", tags=["dev"])

        @dev.get("/outbox")
        async def outbox(to: str | None = None):
            """Development only: mail sent with the memory backend by any process (API or worker), newest last."""
            from app.core.ratelimit import get_redis

            try:
                rows = [json.loads(x) for x in await get_redis().lrange(mail.DEV_OUTBOX_KEY, 0, -1)]
            except Exception:  # noqa: BLE001 - no Redis: this process's own mail
                rows = [m.__dict__ for m in mail.OUTBOX]
            return [m for m in rows if to is None or m["to"] == to.lower()][-20:]

        @dev.get("/sms")
        async def sms_outbox(to: str | None = None):
            """Development only: text messages sent with the memory backend, newest last."""
            from app.core.ratelimit import get_redis
            from app.services import sms

            try:
                rows = [json.loads(x) for x in await get_redis().lrange(sms.DEV_OUTBOX_KEY, 0, -1)]
            except Exception:  # noqa: BLE001
                rows = [m.__dict__ for m in sms.OUTBOX]
            return [m for m in rows if to is None or m["to"] == sms.e164(to)][-20:]

        @dev.post("/jobs/{name}")
        async def run_job(name: str):
            """Development only: run one scheduled job now (end-to-end tests don't wait for the clock). The jobs are
            idempotent, so running one early sends nothing twice."""
            from app.jobs import tasks

            allowed = {
                "send_reminders",
                "local_notices",
                "send_digests",
                "newsletter_tick",
                "purge_history",
                "analytics_flush",
                "analytics_rollup",
                "analytics_purge",
            }
            if name not in allowed:
                raise HTTPException(404)
            return await getattr(tasks, name)({})

        api.include_router(dev)
        api.include_router(billing.dev)

    app.include_router(api)
    return app


app = create_app()
