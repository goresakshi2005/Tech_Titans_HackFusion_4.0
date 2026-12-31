"""Nivaran AI API. Startup: apply schema, validate + load the three CSVs (fail fast on a bad file)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import observability
from app.config import settings
from app.db.session import SessionLocal, apply_schema
from app.services import officer_notifications
from app.services.insights import scheduled_insights
from app.routers import admin, analytics, assistant, audit, auth, grievances, incidents, insights, intake, meta, notifications, open311, policy, proof, public, review, sla, tasks, traces, webhooks, work_orders
from app.seed.embed_history import embed_missing_history, history_embedding_count
from app.seed.load_csvs import load_all
from app.services.sla_predictor import scheduled_run
from app.services.status import PolicyViolation

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("nivaran")


@asynccontextmanager
async def lifespan(app: FastAPI):
    observability.init()
    apply_schema()
    with SessionLocal() as db:
        counts = load_all(db, settings.DATA_DIR)  # raises CSVSchemaError -> process exits
        try:
            counts["history_embedded_now"] = embed_missing_history(db)
            counts["history_with_embedding"] = history_embedding_count(db)
        except Exception as exc:  # noqa: BLE001 - the API must still start; /api/meta/health reports it
            log.error("history embedding skipped: %s", exc)
        try:  # the officer's bell also shows what happened before it existed (docs/DECISIONS.md #193)
            counts["officer_notifications_backfilled"] = officer_notifications.backfill(db)
        except Exception as exc:  # noqa: BLE001 - a convenience: the API must still start without it
            db.rollback()
            log.error("officer notifications backfill skipped: %s", type(exc).__name__)
    log.info("startup complete; data loaded from %s: %s", settings.DATA_DIR, counts)
    scheduler = BackgroundScheduler(timezone="UTC")
    if settings.SLA_JOB_INTERVAL_SECONDS > 0:
        scheduler.add_job(scheduled_run, "interval", seconds=settings.SLA_JOB_INTERVAL_SECONDS, max_instances=1, coalesce=True)
    if settings.INSIGHTS_JOB_INTERVAL_SECONDS > 0:
        scheduler.add_job(scheduled_insights, "interval", seconds=settings.INSIGHTS_JOB_INTERVAL_SECONDS, max_instances=1, coalesce=True)
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)
    observability.shutdown()


app = FastAPI(
    title="Nivaran AI - Mock Grievance Backend",
    version="0.1.0",
    description="HackFusion 4.0 Agentic AI grievance redressal. Reference data from the three official CSVs.",
    lifespan=lifespan,
)
app.include_router(meta.router)
app.include_router(auth.router)
app.include_router(intake.router)
app.include_router(review.router)
app.include_router(grievances.router)
app.include_router(webhooks.router)
app.include_router(admin.router)
app.include_router(incidents.router)
app.include_router(traces.router)
app.include_router(sla.router)
app.include_router(audit.router)
app.include_router(analytics.router)
app.include_router(insights.router)
app.include_router(public.router)
app.include_router(proof.router)
app.include_router(policy.router)
app.include_router(open311.router)
app.include_router(work_orders.router)
app.include_router(tasks.router)
app.include_router(notifications.router)
app.include_router(assistant.router)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    code = {404: "not_found", 401: "unauthorized", 403: "forbidden", 409: "conflict", 429: "too_many_requests"}.get(
        exc.status_code, "http_error")
    response = _error(exc.status_code, code, str(exc.detail))
    response.headers.update(exc.headers or {})  # e.g. Retry-After
    return response


@app.exception_handler(PolicyViolation)
async def policy_violation_handler(_: Request, exc: PolicyViolation) -> JSONResponse:
    return _error(409, "policy_violation", str(exc))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Do not echo the rejected input: it can contain the citizen's text.
    detail = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
    return _error(422, "validation_error", detail)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error")
    return _error(500, "internal_error", exc.__class__.__name__)


# Last, so that every API route is matched first (docs/DECISIONS.md #173).
if settings.WEB_DIST:
    from app.web_dist import mount_web

    mount_web(app, settings.WEB_DIST)
