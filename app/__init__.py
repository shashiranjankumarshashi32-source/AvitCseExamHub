"""ExamHub ASGI entry and request boundaries."""

import asyncio
import json
import logging
import os
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

load_dotenv()
from .auth import _user_ctx, _user_loaded_ctx
from .compat import BASE_DIR, _json_cache_ctx, _req_ctx
from .db import shutdown_pool, close_db, get_db, init_db, _using_pg


def _startup():
    try:
        if os.getenv("EXAMHUB_ENV") != "production":
            init_db()
        get_db().execute("SELECT archived, attempt_number FROM attempts LIMIT 0")
        get_db().execute("SELECT attempt_id FROM grading_jobs LIMIT 0")
        get_db().execute("SELECT token, lease_until FROM grading_claims LIMIT 0")
    finally:
        close_db()


async def _recover(work):

    while True:
        try:
            await run_in_threadpool(work)
        except Exception:
            logging.exception("Maintenance failed in %s", work.__name__)
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    await run_in_threadpool(_startup)
    from .routes.api import expire_attempts, drain_grades

    # A slow judge must never delay expiry of unrelated attempts.
    tasks = [asyncio.create_task(_recover(work)) for work in (expire_attempts, drain_grades)]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await run_in_threadpool(shutdown_pool)


def create_app():
    production = os.getenv("EXAMHUB_ENV") == "production"
    key = os.getenv("CAMPUSRANK_SECRET") or (
        "" if production else secrets.token_hex(32)
    )
    origin = os.getenv("PUBLIC_ORIGIN", "").rstrip("/")
    if len(key) < 32 or (
        production
        and (
            not _using_pg()
            or not origin.startswith("https://")
            or len(os.getenv("JUDGE_TOKEN", "")) < 32
        )
    ):
        raise RuntimeError(
            "Set a long secret, PostgreSQL DSN, HTTPS PUBLIC_ORIGIN and judge token."
        )
    app = FastAPI(
        title="AvitCseExamHub",
        lifespan=lifespan,
        openapi_url=None if production else "/openapi.json",
    )
    app.state.secret = key.encode()
    app.add_middleware(
        SessionMiddleware,
        secret_key=key,
        max_age=43200,
        same_site="lax",
        https_only=production or os.getenv("SESSION_COOKIE_SECURE") == "true",
    )
    windows = defaultdict(deque)

    @app.exception_handler(HTTPException)
    async def http_error(req, exc):
        return JSONResponse({"error": str(exc.detail)}, exc.status_code)

    @app.middleware("http")
    async def context(req: Request, call_next):
        def fail(msg, status):
            return JSONResponse({"error": msg}, status)

        path = req.url.path
        body = {}
        req.state.paper = None
        if req.method not in ("GET", "HEAD", "OPTIONS"):
            expected = origin or str(req.base_url).rstrip("/")
            given = req.headers.get("origin")
            if (
                (given and given != expected)
                or (production and not given)
                or req.headers.get("sec-fetch-site") == "cross-site"
            ):
                return fail("Request origin not allowed.", 403)
            if path.startswith(("/api/auth/", "/api/admin/login")):
                now = time.monotonic()
                if len(windows) > 4096:
                    for k in list(windows):
                        if not windows[k] or windows[k][-1] < now - 60:
                            del windows[k]
                # Keep a generous shared-IP allowance for campus NAT.
                bucket = windows[(req.client.host if req.client else "", path)]
                while bucket and bucket[0] < now - 60:
                    bucket.popleft()
                if len(bucket) >= 2400:
                    return fail("Too many requests.", 429)
                bucket.append(now)
            ct = req.headers.get("content-type", "").partition(";")[0].strip().lower()
            limit = (
                6 * 1024 * 1024
                if path.startswith("/api/faculty/paper/")
                else 1024 * 1024
            )
            buf = bytearray()
            async for chunk in req.stream():
                if len(buf) + len(chunk) > limit:
                    return fail("Request too large.", 413)
                buf.extend(chunk)
            if ct == "multipart/form-data" and path == "/api/faculty/paper/parse":

                async def receive():
                    return {
                        "type": "http.request",
                        "body": bytes(buf),
                        "more_body": False,
                    }

                try:
                    async with Request(req.scope, receive).form(
                        max_files=1, max_fields=3
                    ) as data:
                        file = data.get("file")
                        if not getattr(file, "filename", None):
                            return fail("Choose a file.", 400)
                        req.state.paper = (file.filename, await file.read())
                except Exception:
                    return fail("Invalid multipart upload.", 400)
            elif buf:
                if ct != "application/json":
                    return fail("Expected JSON.", 415)
                try:
                    body = json.loads(buf)
                except (ValueError, RecursionError):
                    return fail("Malformed JSON.", 400)
                if not isinstance(body, dict):
                    return fail("Expected a JSON object.", 422)
            if path.startswith(("/api/auth/", "/api/admin/login")) and "email" in body:
                email = str(body["email"]).strip().lower()
                if len(email) > 254:
                    return fail("Email too long.", 422)
                b = windows[(email, path, "account")]
                while b and b[0] < now - 60:
                    b.popleft()
                if len(b) >= (3 if path.endswith("forgot-password") else 12):
                    return fail("Please wait before trying again.", 429)
                b.append(now)
            for field, size in {
                "name": 120,
                "reg_no": 60,
                "faculty_id": 60,
                "mobile": 20,
                "department": 60,
                "branch": 60,
                "email": 254,
                "password": 128,
                "new_password": 128,
                "confirm_password": 128,
                "title": 160,
                "code": 100000,
                "sql_schema": 100000,
                "start_at": 40,
                "end_at": 40,
                "language": 12,
                "otp": 12,
            }.items():
                v = body.get(field)
                if v is not None and (not isinstance(v, str) or len(v) > size):
                    return fail("Invalid or oversized field: " + field, 422)
            if body.get("language") not in (None, "python", "java", "sql"):
                return fail("Unsupported language.", 422)
        tokens = [
            (v, v.set(x))
            for v, x in (
                (_req_ctx, req),
                (_user_loaded_ctx, False),
                (_user_ctx, None),
                (_json_cache_ctx, body),
            )
        ]
        try:
            response = await call_next(req)
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "same-origin"
            response.headers["Content-Security-Policy"] = (
                "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
            )
            if not path.startswith("/static/"):
                response.headers["Cache-Control"] = "no-store"
            return response
        finally:
            for v, t in reversed(tokens):
                v.reset(t)

    app.mount(
        "/static",
        StaticFiles(directory=os.path.join(BASE_DIR, "static")),
        name="static",
    )
    from .routes.views import views_bp
    from .routes.api import api_bp

    app.include_router(views_bp.router)
    app.include_router(api_bp.router, prefix="/api")
    return app
