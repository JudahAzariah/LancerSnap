import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import db
from app.ai import ProviderNotConfigured, get_provider
from app.analysis import (
    AnalysisQueue,
    AnalysisWorker,
    DisabledQueue,
    safe_detect_duplicates,
    set_analysis_queue,
)
from app.api import (
    admin_routing,
    admin_users,
    analysis,
    analytics,
    category,
    duplicates,
    health,
    me,
    media,
    notifications,
    reference,
    reports,
    review,
    staff,
    workflow,
)
from app.config import Settings, get_settings
from app.decision import DecisionNotConfigured, get_decision_runner
from app.decision.service import DecisionRunner
from app.notifications import (
    InAppChannel,
    NoNotifier,
    NotificationWorker,
    Notifier,
    set_notifier,
)
from app.storage import storage_from_settings

logger = logging.getLogger("app")


def build_analysis_queue(settings: Settings) -> AnalysisQueue:
    """Start AI analysis if it is configured. Reports are accepted either way."""
    try:
        provider = get_provider(settings)
    except ProviderNotConfigured as error:
        logger.error("AI analysis is off: %s", error)
        return DisabledQueue()
    if provider is None:
        logger.info("AI analysis is off (AI_PROVIDER=disabled)")
        return DisabledQueue()
    storage = storage_from_settings(settings)
    if storage is None or not settings.database_url:
        logger.error("AI analysis is off: database or photo storage is not configured")
        return DisabledQueue()
    decision = build_decision_runner(settings)
    worker = AnalysisWorker(
        provider=provider,
        storage=storage,
        connect=db.connection,
        max_attempts=settings.ai_max_attempts,
        confidence_threshold=settings.ai_confidence_threshold,
        find_duplicates=partial(
            safe_detect_duplicates,
            window_hours=settings.duplicate_window_hours,
            text_threshold=settings.duplicate_text_threshold,
        ),
        decision=decision,
    )
    worker.start()
    logger.info("AI analysis is on: %s / %s", provider.name, provider.model)
    return worker


def build_decision_runner(settings: Settings) -> DecisionRunner | None:
    """The bounded decision layer (LS-30). Without it, nothing is routed automatically."""
    try:
        runner = get_decision_runner(settings)
    except DecisionNotConfigured as error:
        logger.error("Bounded decisions are off, so every report goes to manual review: %s", error)
        return None
    if runner is None:
        logger.info("Bounded decisions are off (DECISION_PROVIDER=disabled): manual review only")
        return None
    logger.info("Bounded decisions are on: %s / %s", runner.provider.name, runner.provider.model)
    return runner


def build_notifier(settings: Settings) -> Notifier:
    """Deliver student notifications in-app (OQ-06 decision, LS-21) when there is a database."""
    if not settings.database_url:
        return NoNotifier()
    worker = NotificationWorker(channel=InAppChannel(), connect=db.connection)
    worker.start()
    logger.info("Student notifications are on: in-app")
    return worker


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    notifier = build_notifier(settings)
    set_notifier(notifier)
    queue = build_analysis_queue(settings)
    set_analysis_queue(queue)
    yield
    if isinstance(queue, AnalysisWorker):
        queue.stop()
    set_analysis_queue(DisabledQueue())
    if isinstance(notifier, NotificationWorker):
        notifier.stop()
    set_notifier(NoNotifier())
    db.close_pool()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    # The API docs list every endpoint, so they are only served when asked for (LS-33).
    docs = settings.api_docs
    app = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(me.router)
    app.include_router(admin_users.router)
    app.include_router(admin_routing.router)
    app.include_router(analytics.router)
    app.include_router(reference.router)
    app.include_router(reference.admin_router)
    app.include_router(media.router)
    app.include_router(reports.router)
    app.include_router(analysis.router)
    app.include_router(duplicates.router)
    app.include_router(category.router)
    app.include_router(review.router)
    app.include_router(staff.router)
    app.include_router(workflow.router)
    app.include_router(notifications.router)
    return app


app = create_app()
