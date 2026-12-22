"""CampusRank Py — College Coding Assessment & Proctored Exam Platform (Python/Flask)."""
from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, redirect, request, url_for, session

load_dotenv()

from .db import get_db, init_db, close_db
from .seed import seed_database


def create_app(test_config: dict | None = None) -> Flask:
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    app = Flask(
        __name__,
        template_folder=os.path.join(base_dir, "templates"),
        static_folder=os.path.join(base_dir, "static"),
    )

    app.config.from_mapping(
        SECRET_KEY=os.environ.get("CAMPUSRANK_SECRET") or secrets.token_hex(32),
        DATABASE=os.path.join(base_dir, "data", "campusrank_py.sqlite"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "").lower() in ("1", "true", "yes"),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        JSON_SORT_KEYS=False,
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)

    app.teardown_appcontext(close_db)

    with app.app_context():
        init_db()
        seed_database()

    from .routes.views import views_bp
    from .routes.api import api_bp

    app.register_blueprint(views_bp)
    app.register_blueprint(api_bp, url_prefix="/api")

    @app.template_filter("fmt_dt")
    def fmt_dt(val: str | None) -> str:
        if not val:
            return "—"
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt.astimezone().strftime("%b %d, %I:%M %p")
        except Exception:
            return str(val)

    @app.template_filter("fmt_dur")
    def fmt_dur(sec: int | float | None) -> str:
        s = max(0, int(sec or 0))
        h, rem = divmod(s, 3600)
        m, r = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{r:02d}" if h else f"{m:02d}:{r:02d}"

    @app.template_filter("fmt_md")
    def fmt_md(val: str | None) -> str:
        import html as _html
        import re as _re
        from markupsafe import Markup
        s = _html.escape(str(val or ""))
        s = _re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", s)
        s = _re.sub(r"`([^`\n]+)`", r'<code class="inline-code">\1</code>', s)
        s = s.replace("\n", "<br>")
        return Markup(s)

    @app.template_filter("initials")
    def initials(name: str | None) -> str:
        parts = [p for p in str(name or "?").split() if p]
        return "".join(p[0].upper() for p in parts[:2]) or "?"

    @app.context_processor
    def inject_globals():
        user = None
        uid = session.get("user_id")
        if uid:
            db = get_db()
            row = db.execute(
                "SELECT id, name, email, role, roll_no, mobile, department, semester, year, section, account_status FROM users WHERE id = ? AND account_status = 'ACTIVE'",
                (uid,),
            ).fetchone()
            if row:
                user = dict(row)
            else:
                session.clear()
        return {
            "current_user": user,
            "server_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }

    @app.errorhandler(404)
    def handle_404(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Not found"}), 404
        return render_template("error.html", code=404, message="Page not found."), 404

    return app
