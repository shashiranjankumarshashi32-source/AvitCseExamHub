"""AvitCseExamHub — College Coding Assessment & Proctored Exam Platform (FastAPI)."""
from __future__ import annotations

import json
import os
import secrets
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

load_dotenv()

from .auth import _user_ctx, _user_loaded_ctx
from .compat import BASE_DIR, _json_cache_ctx, _req_ctx
from .db import close_db, init_db
from .seed import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_database()
    close_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="AvitCseExamHub", lifespan=lifespan)

    secret_key = os.environ.get("CAMPUSRANK_SECRET") or secrets.token_hex(32)
    https_only = os.environ.get("SESSION_COOKIE_SECURE", "").lower() in ("1", "true", "yes")
    app.add_middleware(
        SessionMiddleware,
        secret_key=secret_key,
        max_age=12 * 3600,
        same_site="lax",
        https_only=https_only,
    )

    @app.middleware("http")
    async def _request_context_middleware(request: Request, call_next):
        tok_req = _req_ctx.set(request)
        tok_ul = _user_loaded_ctx.set(False)
        tok_u = _user_ctx.set(None)
        parsed_json = {}
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            ct = (request.headers.get("content-type") or "").lower()
            if "application/json" in ct or "text/plain" in ct:
                try:
                    raw = await request.body()
                    if raw:
                        parsed_json = json.loads(raw.decode("utf-8"))
                except Exception:
                    parsed_json = {}
        tok_j = _json_cache_ctx.set(parsed_json)
        try:
            response = await call_next(request)
            return response
        finally:
            close_db()
            _json_cache_ctx.reset(tok_j)
            _user_ctx.reset(tok_u)
            _user_loaded_ctx.reset(tok_ul)
            _req_ctx.reset(tok_req)

    app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

    from .routes.views import views_bp
    from .routes.api import api_bp

    app.include_router(views_bp.router)
    app.include_router(api_bp.router, prefix="/api")

    return app
