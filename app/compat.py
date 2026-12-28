"""FastAPI/Starlette request, session, template, and response helpers."""

from __future__ import annotations

import json
import os
import re
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

_req_ctx: ContextVar[Request | None] = ContextVar("_req_ctx", default=None)
_json_cache_ctx: ContextVar[Any] = ContextVar("_json_cache_ctx", default=None)

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))


def _fmt_dt(val: str | None) -> str:
    if not val:
        return "—"
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        return dt.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime(
            "%b %d, %I:%M %p IST"
        )
    except Exception:
        return str(val)


def _fmt_md(text: str | None) -> Markup:
    if not text:
        return Markup("")
    s = str(text)
    s = re.sub(r"&", "&amp;", s)
    s = re.sub(r"<", "&lt;", s)
    s = re.sub(r">", "&gt;", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = s.replace("\n", "<br>")
    return Markup(s)


def _initials(name: str | None) -> str:
    parts = [p for p in str(name or "").strip().split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def fmt_dur(seconds):
    if seconds is None:
        return "—"
    hours, tail = divmod(max(0, int(seconds)), 3600)
    return f"{hours:02}:{tail//60:02}:{tail%60:02}"


templates.env.filters["fmt_dur"] = fmt_dur
templates.env.filters["fmt_dt"] = _fmt_dt
templates.env.filters["fmt_md"] = _fmt_md
templates.env.filters["initials"] = _initials

# Flask endpoint -> FastAPI path mapping for templates & url_for()
_ENDPOINT_PATHS = {
    "views.auth_page": "/auth",
    "views.admin_login_page": "/admin/login",
    "views.dashboard": "/dashboard",
    "views.practice_list": "/practice",
    "views.practice_solve": "/practice/{problem_id}",
    "views.exam_lobby": "/exam/{exam_id}",
    "views.exam_ide": "/exam/{exam_id}/ide/{attempt_id}",
    "views.exam_results": "/exam/{exam_id}/results/{attempt_id}",
    "views.faculty_overview": "/faculty",
    "views.faculty_exam_detail": "/faculty/exams/{exam_id}",
    "views.admin_portal": "/admin",
    "views.admin_overview": "/admin",
    "views.logout": "/logout",
    "views.logout_page": "/logout",
}


def url_for(endpoint: str, **values: Any) -> str:
    if endpoint == "static":
        fn = values.get("filename", "")
        return f"/static/{fn.lstrip('/')}"
    tmpl = _ENDPOINT_PATHS.get(endpoint)
    if tmpl is not None:
        return tmpl.format(**values)
    req = _req_ctx.get()
    if req is not None:
        return str(req.url_for(endpoint, **values))
    return "/"


templates.env.globals["url_for"] = url_for


class _RequestProxy:
    def _r(self) -> Request:
        r = _req_ctx.get()
        if r is None:
            raise RuntimeError("No active FastAPI request")
        return r

    @property
    def headers(self):
        return self._r().headers

    @property
    def remote_addr(self) -> str:
        r = self._r()
        return r.client.host if r.client else ""

    @property
    def args(self):
        return self._r().query_params

    @property
    def cookies(self):
        return self._r().cookies

    @property
    def session(self) -> dict:
        return self._r().session

    def get_json(self, silent: bool = False) -> Any:
        val = _json_cache_ctx.get()
        if val is not None:
            return val
        return {}

    @property
    def data(self) -> bytes:
        return b""


class _SessionProxy:
    def _s(self) -> dict:
        r = _req_ctx.get()
        return r.session if r is not None else {}

    def get(self, k: str, default: Any = None) -> Any:
        return self._s().get(k, default)

    def __getitem__(self, k: str) -> Any:
        return self._s()[k]

    def __setitem__(self, k: str, v: Any) -> None:
        self._s()[k] = v

    def __contains__(self, k: str) -> bool:
        return k in self._s()

    def pop(self, k: str, default: Any = None) -> Any:
        return self._s().pop(k, default)

    def clear(self) -> None:
        self._s().clear()

    @property
    def permanent(self) -> bool:
        return True

    @permanent.setter
    def permanent(self, v: bool) -> None:
        pass


request = _RequestProxy()
session = _SessionProxy()


def jsonify(data: Any = None, **kwargs: Any) -> JSONResponse:
    if kwargs and data is None:
        data = kwargs
    return JSONResponse(content=data)


def redirect(location: str, code: int = 302) -> RedirectResponse:
    return RedirectResponse(url=location, status_code=code)


def render_template(template_name: str, **context: Any) -> HTMLResponse:
    from .auth import current_user

    req = _req_ctx.get()
    ctx = {
        "active_page": "views." + req.scope["endpoint"].__name__,
        "request": req,
        "current_user": current_user(),
        **context,
    }
    return templates.TemplateResponse(req, template_name, ctx)


def abort(status_code: int, detail: str = "") -> None:
    raise HTTPException(status_code=status_code, detail=detail)


class Blueprint:
    """Drop-in Flask Blueprint that registers routes on a FastAPI APIRouter."""

    def __init__(self, name: str, import_name: str = ""):
        self.name = name
        self.router = APIRouter()

    def _add(self, path: str, methods: list[str], fn):
        # Convert Flask <type:param> or <param> to FastAPI {param}
        fa_path = re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", path)
        _ENDPOINT_PATHS[f"{self.name}.{fn.__name__}"] = fa_path

        def dispatch(req: Request):
            # Path params are passed as **req.path_params
            res = fn(**req.path_params)
            if isinstance(res, tuple) and len(res) == 2:
                body, status = res
                if isinstance(body, Response):
                    body.status_code = status
                    return body
                return JSONResponse(content=body, status_code=status)
            if isinstance(res, Response):
                return res
            if isinstance(res, str):
                return HTMLResponse(content=res)
            return JSONResponse(content=res)

        def endpoint(req: Request):
            # Run the complete sync transaction and its cleanup on one worker thread.
            from .db import close_db
            from .judge import JudgeUnavailable
            import sqlite3
            import psycopg

            try:
                return dispatch(req)
            except JudgeUnavailable:
                return JSONResponse(
                    {
                        "error": "Grader unavailable. Your saved work is retained. Retry shortly."
                    },
                    503,
                )
            except (sqlite3.IntegrityError, psycopg.IntegrityError):
                return JSONResponse(
                    {
                        "error": "Record conflicts with existing data. Refresh and retry."
                    },
                    409,
                )
            except (sqlite3.OperationalError, psycopg.OperationalError):
                import logging

                logging.error("Storage unavailable for %s", fn.__name__)
                return JSONResponse(
                    {"error": "Storage temporarily unavailable. Retry shortly."}, 503
                )
            except (ValueError, TypeError, OverflowError):
                import logging

                logging.info("Invalid parameters in %s", fn.__name__)
                return JSONResponse(
                    {
                        "error": "Invalid data. Check field types, dates and numeric limits."
                    },
                    422,
                )
            finally:
                close_db()

        endpoint.__name__ = fn.__name__
        self.router.add_api_route(fa_path, endpoint, methods=methods)
        return fn

    def get(self, path: str):
        return lambda fn: self._add(path, ["GET"], fn)

    def post(self, path: str):
        return lambda fn: self._add(path, ["POST"], fn)

    def put(self, path: str):
        return lambda fn: self._add(path, ["PUT"], fn)

    def delete(self, path: str):
        return lambda fn: self._add(path, ["DELETE"], fn)

    def route(self, path: str, methods: list[str] | None = None):
        return lambda fn: self._add(path, methods or ["GET"], fn)
