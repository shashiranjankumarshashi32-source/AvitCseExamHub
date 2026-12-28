"""Authentication helpers & RBAC decorators for CampusRank Py."""

from __future__ import annotations

from contextvars import ContextVar
from functools import wraps
import re
from typing import Callable

from werkzeug.security import check_password_hash, generate_password_hash

from .compat import jsonify, redirect, request, session, url_for
from .db import get_db

_user_ctx: ContextVar[dict | None] = ContextVar("_user_ctx", default=None)
_user_loaded_ctx: ContextVar[bool] = ContextVar("_user_loaded_ctx", default=False)

_MOBILE_UA_RE = re.compile(
    r"android|iphone|ipad|ipod|mobile|windows phone|webos|blackberry|opera mini|iemobile",
    re.I,
)


def is_mobile_request() -> bool:
    ua = request.headers.get("User-Agent") or ""
    return bool(_MOBILE_UA_RE.search(ua))


def hash_password(password: str) -> str:
    return generate_password_hash(password, method="scrypt")


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False
    return check_password_hash(stored_hash, password)


def current_user() -> dict | None:
    if _user_loaded_ctx.get():
        return _user_ctx.get()
    uid = session.get("user_id")
    if not uid:
        _user_ctx.set(None)
        _user_loaded_ctx.set(True)
        return None
    row = (
        get_db()
        .execute(
            "SELECT id, name, email, role, roll_no, mobile, department, semester, year, section, account_status, session_version, created_at FROM users WHERE id = ?",
            (uid,),
        )
        .fetchone()
    )
    if row and (
        row["account_status"] != "ACTIVE"
        or row["session_version"] != session.get("version")
    ):
        session.clear()
        _user_ctx.set(None)
        _user_loaded_ctx.set(True)
        return None
    u = dict(row) if row else None
    if u is None:
        session.clear()
    _user_ctx.set(u)
    _user_loaded_ctx.set(True)
    return u


def login_required(fn: Callable):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("views.auth_page"))
        return fn(*args, **kwargs)

    return wrapper


def faculty_required(fn: Callable):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return redirect(url_for("views.auth_page"))
        if user["role"] not in ("FACULTY", "ADMIN"):
            return redirect(url_for("views.dashboard"))
        return fn(*args, **kwargs)

    return wrapper


def admin_required(fn: Callable):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return redirect(url_for("views.admin_login_page"))
        if user["role"] != "ADMIN":
            return redirect(
                url_for(
                    "views.faculty_overview"
                    if user["role"] == "FACULTY"
                    else "views.dashboard"
                )
            )
        return fn(*args, **kwargs)

    return wrapper


def api_login_required(fn: Callable):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return jsonify({"error": "Authentication required."}), 401
        return fn(*args, **kwargs)

    return wrapper


def api_faculty_required(fn: Callable):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return jsonify({"error": "Authentication required."}), 401
        if user["role"] not in ("FACULTY", "ADMIN"):
            return jsonify({"error": "Faculty access required."}), 403
        return fn(*args, **kwargs)

    return wrapper


def api_admin_required(fn: Callable):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return jsonify({"error": "Authentication required."}), 401
        if user["role"] != "ADMIN":
            return jsonify({"error": "Administrator access required."}), 403
        return fn(*args, **kwargs)

    return wrapper
