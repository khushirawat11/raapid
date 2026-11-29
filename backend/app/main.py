"""MedNexa FastAPI application."""
from __future__ import annotations

import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api.routes import router
from .core.config import get_settings
from .core.errors import ClinSureError, RateLimitedError
from .core.ratelimit import SlidingWindowLimiter
from .core.logging import configure_logging, log_event, request_id_var
from .core.utils import new_id
from .services.app_state import AppState

_RID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def create_app(state: AppState | None = None) -> FastAPI:
    settings = state.settings if state else get_settings()
    configure_logging(settings.log_level)
    settings.validate()  # fail fast on invalid/unsafe configuration (ConfigError with a safe message)
    limiter = SlidingWindowLimiter()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.clinsure = state or AppState(settings)
        yield

    app = FastAPI(title="MedNexa API", version="0.1.0", lifespan=lifespan,
                  description="Evidence-first clinical decision-support prototype (synthetic data only).")

    def client_ip(request: Request) -> str:
        if settings.trust_proxy:
            fwd = request.headers.get("x-forwarded-for", "")
            if fwd:
                return fwd.split(",")[0].strip()[:64]
        return request.client.host if request.client else "unknown"

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        if settings.rate_limit_enabled and request.method == "POST" and request.url.path.startswith("/api/"):
            path = request.url.path
            bucket, limit = (("analyze", settings.rate_limit_analyze_per_min) if path == "/api/cases/analyze" else
                             ("eval", settings.rate_limit_eval_per_min) if path == "/api/evaluation/run" else
                             ("post", settings.rate_limit_other_post_per_min))
            ok, retry = limiter.check(client_ip(request), bucket, limit)
            if not ok:
                log_event("rate_limited", bucket=bucket)
                resp = err(429, RateLimitedError.code, RateLimitedError.safe_message)
                resp.headers["Retry-After"] = str(retry)
                return resp
        return await call_next(request)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        incoming = request.headers.get("X-Request-ID", "")
        rid = incoming if _RID.match(incoming) else new_id("req")
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        return response

    # Added last => outermost: CORS headers are applied to app responses, including 429 and handled errors.
    # Explicit origins only (validated at startup); never "*". Credentials are not used, so cookies are never sent.
    app.add_middleware(CORSMiddleware, allow_origins=settings.origin_list, allow_origin_regex=settings.allowed_origin_regex or None,
                       allow_credentials=False, allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type", "X-Request-ID"],
                       expose_headers=["X-Request-ID"], max_age=600)

    def err(status: int, code: str, message: str):
        return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "request_id": request_id_var.get()}},
                            headers={"X-Request-ID": request_id_var.get()})

    @app.exception_handler(ClinSureError)
    async def _app_err(request: Request, exc: ClinSureError):
        status = exc.status_code if exc.status_code != 500 or type(exc) is not ClinSureError else 400
        log_event("request_error", code=exc.code, status=status)
        return err(status, exc.code if type(exc) is not ClinSureError else "BAD_REQUEST", exc.safe_message)

    # Framework-level HTTP errors (unknown route, wrong method) use the same envelope as every other error, with the request id.
    _FRAMEWORK_ERRORS = {404: ("NOT_FOUND", "No such endpoint."), 405: ("METHOD_NOT_ALLOWED", "This method is not allowed for this endpoint.")}

    @app.exception_handler(StarletteHTTPException)
    async def _http_err(request: Request, exc: StarletteHTTPException):
        code, message = _FRAMEWORK_ERRORS.get(exc.status_code, ("HTTP_ERROR", "The request could not be completed."))
        resp = err(exc.status_code, code, message)
        for k, v in (exc.headers or {}).items():
            resp.headers[k] = v
        return resp

    @app.exception_handler(RequestValidationError)
    async def _val_err(request: Request, exc: RequestValidationError):
        # Report field locations and messages only: never echo the submitted values (they may contain patient text).
        msg = "; ".join(f"{'.'.join(str(p) for p in e['loc'][1:]) or 'body'}: {e['msg']}" for e in exc.errors()[:5])
        return err(422, "VALIDATION_ERROR", msg)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log_event("unhandled_error", type=type(exc).__name__)
        return err(500, "INTERNAL_ERROR", "An internal error occurred. Quote the request id when reporting it.")

    app.include_router(router)
    return app


app = create_app()
