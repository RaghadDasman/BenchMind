import structlog
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html, get_redoc_html
from fastapi.responses import HTMLResponse
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler

from app.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.middleware.rate_limit import limiter
from app.middleware.tracing import TracingMiddleware
from app.routers import auth, prompts, datasets, evaluations
from app.routers.evaluations import experiments_router
from app.routers.projects import router as projects_router
from app.routers.model_configs import router as model_configs_router
from app.routers.eval_templates import router as eval_templates_router
from app.routers.exports import router as exports_router
from app.routers.ws import router as ws_router
from app.routers.reports import router as reports_router, comparison_router
from app.routers.rag import collections_router, rag_router
from app.routers.calibration import router as calibration_router
from app.routers.usage import router as usage_router

settings = get_settings()
log = structlog.get_logger()


async def _reap_stuck_runs() -> None:
    """Recover runs stuck in 'processing'. If a worker dies mid-run, the run
    would otherwise stay 'processing' forever (no completion, no failure). On
    startup we fail any run that has been processing longer than the Celery hard
    time limit (2h), so the UI stops showing a phantom in-progress run."""
    from sqlalchemy import text as _text
    from sqlalchemy.ext.asyncio import create_async_engine
    try:
        engine = create_async_engine(settings.database_url)
        async with engine.begin() as conn:
            res = await conn.execute(_text(
                "UPDATE evaluation_runs SET status='failed', "
                "completed_at = now(), "
                "error_message = COALESCE(error_message, "
                "'Run did not finish (worker stopped or timed out); marked failed on startup.') "
                "WHERE status = 'processing' "
                "AND started_at IS NOT NULL "
                "AND started_at < now() - interval '2 hours'"
            ))
            if res.rowcount:
                log.warning("reaped_stuck_runs", count=res.rowcount)
        await engine.dispose()
    except Exception as exc:                       # never block startup on this
        log.warning("reap_stuck_runs_failed", error=str(exc))


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("benchmind_startup", version=settings.app_version)
    await _reap_stuck_runs()
    yield
    log.info("benchmind_shutdown")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url=None,           # نعطّل الـ default ونستخدم custom بدله
    redoc_url=None,
    openapi_url=f"{settings.api_prefix}/openapi.json",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── CORS ──────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.debug else settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# ── Observability: request tracing — PRD Section 9 Advanced ───────────────
app.add_middleware(TracingMiddleware)

# ── Exception handlers ────────────────────────────────────────────────────
register_exception_handlers(app)

# ── Routers ───────────────────────────────────────────────────────────────
prefix = settings.api_prefix
app.include_router(auth.router, prefix=prefix)
app.include_router(projects_router, prefix=prefix)
app.include_router(datasets.router, prefix=prefix)
app.include_router(prompts.router, prefix=prefix)
app.include_router(evaluations.router, prefix=prefix)
app.include_router(model_configs_router, prefix=prefix)
app.include_router(eval_templates_router, prefix=prefix)
app.include_router(exports_router, prefix=prefix)
app.include_router(ws_router, prefix=prefix)
app.include_router(reports_router, prefix=prefix)
app.include_router(comparison_router, prefix=prefix)
app.include_router(experiments_router, prefix=prefix)
app.include_router(collections_router, prefix=prefix)
app.include_router(rag_router, prefix=prefix)
app.include_router(calibration_router, prefix=prefix)
app.include_router(usage_router, prefix=prefix)


@app.get(f"{prefix}/docs", include_in_schema=False)
async def swagger_ui() -> HTMLResponse:
    """Swagger UI — served with jsdelivr CDN (more reliable than unpkg)."""
    return get_swagger_ui_html(
        openapi_url=f"{prefix}/openapi.json",
        title=f"{settings.app_name} — API Docs",
        swagger_js_url="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.9.0/swagger-ui-bundle.js",
        swagger_css_url="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.9.0/swagger-ui.css",
        swagger_favicon_url="https://fastapi.tiangolo.com/img/favicon.png",
    )


@app.get(f"{prefix}/redoc", include_in_schema=False)
async def redoc_ui() -> HTMLResponse:
    return get_redoc_html(
        openapi_url=f"{prefix}/openapi.json",
        title=f"{settings.app_name} — ReDoc",
        redoc_js_url="https://cdn.jsdelivr.net/npm/redoc@latest/bundles/redoc.standalone.js",
    )


@app.get("/dashboard", include_in_schema=False)
async def dashboard():
    """Minimal dashboard frontend (PRD §11 optional frontend)."""
    from fastapi.responses import FileResponse, JSONResponse
    from pathlib import Path as _Path
    index = _Path(__file__).resolve().parent.parent / "frontend" / "index.html"
    if not index.exists():
        # Never 500 on a missing file — tell the caller how to add a frontend.
        return JSONResponse(
            status_code=404,
            content={"detail": "No frontend installed. Add backend/frontend/index.html "
                               "or point this route at your built frontend."},
        )
    return FileResponse(index)


@app.get(f"{prefix}/health")
async def health():
    return {"status": "ok", "version": settings.app_version}


@app.get("/health", include_in_schema=False)
async def root_health():
    return await health()
