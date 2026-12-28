"""REST API blueprint for CampusRank Py."""

from __future__ import annotations

import csv
import io
import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from ..compat import Blueprint, Response, jsonify, request, session

from ..auth import (
    api_admin_required,
    api_faculty_required,
    api_login_required,
    current_user,
    hash_password,
    is_mobile_request,
    verify_password,
)
from ..db import (
    close_db,
    _using_pg,
    actor_label_for_user,
    anon_label,
    get_db,
    log_audit,
    new_id,
    now_iso,
)
from ..mailer import send_approval_email, send_password_reset_otp, send_welcome_email
from ..plagiarism import compute_similarity_pairs
from ..paper_parser import parse_plain_text_paper, parse_uploaded_paper
from ..judge import (
    execute_against_cases,
    get_available_languages,
    get_runner_stats,
    ready,
)
from ..runner import auto_generate_starter
import logging, hashlib, hmac
from fastapi import HTTPException
from .views import exam_matches_user, schedule_state

api_bp = Blueprint("api", __name__)

_COUNTING_EVENTS = {
    "TAB_SWITCH",
    "WINDOW_BLUR",
    "FULLSCREEN_EXIT",
    "DEVTOOLS_OPEN",
    "WINDOW_RESIZE",
    "PAGE_RELOAD",
    "CAMERA_DISABLED",
    "MIC_DISABLED",
}


def _slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:60] or new_id("p")


def _csv_safe(val) -> str:
    s = str(val if val is not None else "")
    return ("'" + s) if s.startswith(("=", "+", "-", "@", "\t", "\r")) else s


def _ensure_attempt_active(db, att):
    if not att or att["status"] != "IN_PROGRESS":
        return False, att
    exp = datetime.fromisoformat(str(att["expires_at"]).replace("Z", "+00:00"))
    if datetime.now(timezone.utc) >= exp:
        return False, _finalize_attempt(
            db,
            att["id"],
            "AUTO_SUBMITTED_TIME",
            "Time limit expired.",
            "TIME_EXPIRED",
            "WARN",
        )
    return True, att


def _otp_digest(uid, otp):
    return hmac.new(
        request._r().app.state.secret, (uid + ":" + otp).encode(), hashlib.sha256
    ).hexdigest()


def _valid_cases(items):
    return (
        isinstance(items, list)
        and 1 <= len(items) <= 50
        and all(
            isinstance(t, dict)
            and isinstance(t.get("expected_output"), str)
            and t["expected_output"].strip()
            and len(t["expected_output"]) <= 64000
            and isinstance(t.get("input", ""), str)
            and len(t.get("input", "")) <= 100000
            and 1 <= int(t.get("weight", 1)) <= 1000
            for t in items
        )
    )


def _draft_allowed(db, att, draft):
    if (
        not isinstance(draft, dict)
        or not isinstance(draft.get("code"), str)
        or len(draft["code"]) > 100000
    ):
        return False
    p = db.execute(
        "SELECT p.problem_type FROM exam_problems ep JOIN problems p ON ep.problem_id=p.id WHERE ep.exam_id=? AND p.id=?",
        (att["exam_id"], draft.get("problem_id")),
    ).fetchone()
    return p and draft.get("language", "python") in (
        ("sql",) if p[0] == "SQL" else ("java", "python")
    )


def _lock_active(db, aid):
    return db.execute(
        "UPDATE attempts SET total_score=total_score WHERE id=? AND status='IN_PROGRESS' AND archived=0",
        (aid,),
    ).rowcount


def _client_ip() -> str:
    fwd = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return fwd or (request.remote_addr or "local")


def _short_ua() -> str:
    ua = request.headers.get("User-Agent") or ""
    if not ua:
        return "Unknown"
    browser = "Browser"
    for name, pat in (
        ("Edge", r"Edg/"),
        ("Chrome", r"Chrome/"),
        ("Firefox", r"Firefox/"),
        ("Safari", r"Safari/"),
    ):
        if re.search(pat, ua):
            browser = name
            break
    os_name = "Device"
    for name, pat in (
        ("Windows", r"Windows"),
        ("macOS", r"Macintosh|Mac OS"),
        ("Android", r"Android"),
        ("iOS", r"iPhone|iPad"),
        ("Linux", r"Linux"),
    ):
        if re.search(pat, ua):
            os_name = name
            break
    return (
        f"{browser} on {os_name}"
        if browser != "Browser" or os_name != "Device"
        else ua[:80]
    )


def _audit(
    db,
    event_type: str,
    status: str = "INFO",
    user=None,
    details: str = "",
    role: str | None = None,
    dept: str | None = None,
) -> None:
    try:
        uid = user["id"] if user else None
        urole = (role or (user["role"] if user else "UNKNOWN")).upper()
        udept = dept if dept is not None else (user["department"] if user else "")
        uroll = user["roll_no"] if user and "roll_no" in user.keys() else ""
        uname = user["name"] if user and "name" in user.keys() else ""
        label = actor_label_for_user(uid, urole, udept, uroll, uname)
        log_audit(
            db,
            user_id=uid,
            role=urole,
            actor_label=label,
            department=udept,
            event_type=event_type,
            status=status,
            details=details,
            ip_address=_client_ip(),
            user_agent=_short_ua(),
        )
    except Exception:
        logging.exception("Audit write failed")
        raise


def _compute_attempt_score(db, attempt_id: str) -> float:
    row = db.execute(
        "SELECT COALESCE(SUM(best),0) FROM (SELECT MAX(score) AS best FROM submissions WHERE attempt_id=? GROUP BY problem_id)",
        (attempt_id,),
    ).fetchone()
    return round(float(row[0] or 0), 2)


def _auto_grade_drafts(db, attempt: dict) -> list:
    writes = []
    probs = db.execute(
        """SELECT p.*, ep.points_override FROM exam_problems ep
           JOIN problems p ON p.id=ep.problem_id WHERE ep.exam_id=?""",
        (attempt["exam_id"],),
    ).fetchall()
    drafts = db.execute(
        "SELECT * FROM code_drafts WHERE attempt_id=? ORDER BY updated_at DESC",
        (attempt["id"],),
    ).fetchall()
    latest: dict[str, dict] = {}
    for d in drafts:
        if d["problem_id"] not in latest and (d["code"] or "").strip():
            latest[d["problem_id"]] = dict(d)
    tasks = []
    for p in probs:
        d = latest.get(p["id"])
        if not d:
            continue
        starters = json.loads(p["starter_code_json"] or "{}")
        if d["code"].strip() == (starters.get(d["language"], "")).strip():
            continue
        dup = db.execute(
            "SELECT id FROM submissions WHERE attempt_id=? AND problem_id=? AND language=? AND code=? LIMIT 1",
            (attempt["id"], p["id"], d["language"], d["code"]),
        ).fetchone()
        if dup:
            continue
        max_pts = (
            p["points_override"] if p["points_override"] is not None else p["points"]
        )
        tcs = [
            dict(tc)
            for tc in db.execute(
                "SELECT * FROM test_cases WHERE problem_id=? ORDER BY sort_order",
                (p["id"],),
            ).fetchall()
        ]
        tasks.append((dict(p), d, max_pts, tcs))
    close_db()
    for p, d, max_pts, tcs in tasks:
        res = execute_against_cases(
            d["language"],
            d["code"],
            tcs,
            p["time_limit_ms"],
            max_pts,
            p["sql_schema"] or "",
        )
        writes.append(
            (
                """INSERT INTO submissions (id, attempt_id, exam_id, problem_id, user_id, language, code, status,
               passed_count, total_count, score, max_score, execution_ms, time_taken_sec, results_json, is_auto_graded, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '[]', 1, ?)""",
                (
                    new_id("sub"),
                    attempt["id"],
                    attempt["exam_id"],
                    p["id"],
                    attempt["user_id"],
                    d["language"],
                    d["code"],
                    res["overallStatus"],
                    res["passedCount"],
                    res["totalCount"],
                    res["score"],
                    max_pts,
                    res["totalTimeMs"],
                    now_iso(),
                ),
            )
        )
    return writes


def _complete(db, aid):
    # Claim in a short transaction. A crashed worker loses its lease.
    token = new_id("lease")
    until = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
    claimed = db.execute(
        """INSERT INTO grading_claims (attempt_id,token,lease_until)
           SELECT attempt_id,?,? FROM grading_jobs WHERE attempt_id=?
           ON CONFLICT(attempt_id) DO UPDATE SET token=excluded.token,lease_until=excluded.lease_until
           WHERE grading_claims.lease_until<=?""", (token, until, aid, now_iso())
    ).rowcount
    db.commit()
    if not claimed:
        return
    job = db.execute("SELECT * FROM grading_jobs WHERE attempt_id=?", (aid,)).fetchone()
    row = db.execute("SELECT * FROM attempts WHERE id=?", (aid,)).fetchone()
    try:
        writes = _auto_grade_drafts(db, dict(row))
    except Exception:
        close_db()
        db = get_db()
        retry = (datetime.now(timezone.utc) + timedelta(seconds=10)).isoformat().replace("+00:00", "Z")
        db.execute("UPDATE grading_claims SET lease_until=? WHERE attempt_id=? AND token=?", (retry, aid, token))
        db.commit()
        raise
    db = get_db()
    # Fence out stale workers before committing any marks.
    if not db.execute("DELETE FROM grading_claims WHERE attempt_id=? AND token=?", (aid, token)).rowcount:
        db.rollback()
        return
    db.execute("DELETE FROM grading_jobs WHERE attempt_id=?", (aid,))
    for query, args in writes:
        db.execute(query, args)
    score = _compute_attempt_score(db, aid)
    db.execute(
        "UPDATE attempts SET total_score=?,status=? WHERE id=? AND status='GRADING'",
        (score, job["target_status"], aid),
    )
    db.execute(
        """INSERT INTO proctor_events (id,attempt_id,exam_id,user_id,event_type,severity,counts_as_violation,details,created_at)
                  VALUES (?,?,?,?,?,?,0,?,?)""",
        (
            new_id("ev"),
            aid,
            row["exam_id"],
            row["user_id"],
            job["event"],
            job["severity"],
            job["reason"],
            job["created_at"],
        ),
    )
    log_audit(db, role="SYSTEM", actor_label="Grading worker",
              event_type="GRADE_RECORDED", status="SUCCESS",
              details=f"Attempt {aid} completed with {score}/{row['max_score']}")
    db.commit()


def _finalize_attempt(
    db, attempt_id, status, reason, event_type, severity="INFO", *, defer=False, require_transition=False
):
    ts = now_iso()
    changed = db.execute(
        "UPDATE attempts SET status='GRADING',submitted_at=?,termination_reason=? WHERE id=? AND status='IN_PROGRESS' AND archived=0",
        (ts, reason, attempt_id),
    ).rowcount
    if changed:
        db.execute(
            "INSERT INTO grading_jobs VALUES (?,?,?,?,?,?)",
            (attempt_id, status, reason, event_type, severity, ts),
        )
        db.commit()
        if defer:
            return None
    elif require_transition:
        db.rollback()
        return None
    row = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    return dict(row) if row else None


def expire_attempts():
    try:
        db = get_db()
        expired = db.execute(
            "SELECT id FROM attempts WHERE status='IN_PROGRESS' AND expires_at<=? ORDER BY expires_at LIMIT 200",
            (now_iso(),),
        ).fetchall()
        for row in expired:
            _finalize_attempt(
                db,
                row[0],
                "AUTO_SUBMITTED_TIME",
                "Time limit expired.",
                "TIME_EXPIRED",
                "WARN",
                defer=True,
            )
    finally:
        close_db()


def drain_grades():
    try:
        db = get_db()
        jobs = db.execute(
            """SELECT j.attempt_id FROM grading_jobs j LEFT JOIN grading_claims c ON c.attempt_id=j.attempt_id
               WHERE c.lease_until IS NULL OR c.lease_until<=?
               ORDER BY COALESCE(c.lease_until,j.created_at),j.attempt_id LIMIT 100""", (now_iso(),)
        ).fetchall()
        for job in jobs:
            try:
                _complete(get_db(), job[0])
            except Exception:
                close_db()
                logging.exception("Grading retry deferred")
    finally:
        close_db()


def sweep():
    """Run one bounded maintenance cycle from the CLI or a regression test."""
    expire_attempts()
    drain_grades()


def _archive_attempt(db, att: dict, approved_by: str, reason: str) -> int:
    db.execute(
        "UPDATE retest_requests SET status='APPROVED',reviewed_by=?,reviewed_at=? WHERE attempt_id=? AND status='PENDING'",
        (approved_by, now_iso(), att["id"]),
    )
    if not db.execute(
        "UPDATE attempts SET archived=1 WHERE id=? AND archived=0 AND status NOT IN ('IN_PROGRESS','GRADING')",
        (att["id"],),
    ).rowcount:
        raise HTTPException(409, "Finish this attempt before granting a retest.")
    cnt = db.execute(
        "SELECT COUNT(*) FROM attempt_history WHERE exam_id=? AND user_id=?",
        (att["exam_id"], att["user_id"]),
    ).fetchone()[0]
    db.execute(
        """INSERT INTO attempt_history (
            id, exam_id, user_id, old_attempt_id, attempt_number, status, total_score, max_score,
            violation_count, termination_reason, retest_reason, started_at, submitted_at, archived_at, approved_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            new_id("hist"),
            att["exam_id"],
            att["user_id"],
            att["id"],
            cnt + 1,
            att["status"],
            att["total_score"],
            att["max_score"],
            att["violation_count"],
            att.get("termination_reason", ""),
            reason[:400],
            att.get("started_at"),
            att.get("submitted_at"),
            now_iso(),
            approved_by,
        ),
    )
    return cnt + 1


# ==================== HEALTH ====================
@api_bp.get("/ready")
def readiness():
    try:
        db = get_db()
        db.execute("SELECT id FROM attempts LIMIT 0")
        configured = bool(
            db.execute(
                "SELECT 1 FROM users WHERE role='ADMIN' AND account_status='ACTIVE' LIMIT 1"
            ).fetchone()
        )
        ok = configured and ready()
    except Exception:
        ok = False
    return jsonify({"ok": ok}), 200 if ok else 503


@api_bp.get("/health")
def health():
    return jsonify(
        {
            "ok": True,
            "stack": "FastAPI + " + ("PostgreSQL" if _using_pg() else "SQLite"),
            "serverTime": now_iso(),
            "runner": get_runner_stats(),
            "languages": [
                {k: v for k, v in l.items() if k != "cmd"}
                for l in get_available_languages()
            ],
        }
    )


# ==================== AUTH (STUDENT + FACULTY/STAFF) ====================
@api_bp.post("/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row:
        _audit(db, "LOGIN_FAILED", "FAILED", details="Unrecognized email login attempt")
        db.commit()
        return jsonify({"error": "Invalid email or password."}), 401
    if not verify_password(password, row["password_hash"]):
        _audit(db, "LOGIN_FAILED", "FAILED", user=row, details="Incorrect password")
        db.commit()
        return jsonify({"error": "Invalid email or password."}), 401
    if row["account_status"] == "PENDING":
        _audit(
            db,
            "LOGIN_FAILED",
            "FAILED",
            user=row,
            details=f"Blocked: pending approval ({row['role']})",
        )
        db.commit()
        msg = (
            "Your Student account is pending approval by your Faculty."
            if row["role"] == "STUDENT"
            else "Your Faculty/Staff account is pending approval by the Administrator."
        )
        return jsonify({"error": msg}), 403
    if row["account_status"] == "REJECTED":
        _audit(
            db,
            "LOGIN_FAILED",
            "FAILED",
            user=row,
            details="Blocked: account request declined",
        )
        db.commit()
        return jsonify({"error": "Your account request was declined."}), 403
    session.clear()
    session["user_id"] = row["id"]
    session["version"] = row["session_version"]
    _audit(
        db, "LOGIN_SUCCESS", "SUCCESS", user=row, details=f"Signed in ({row['role']})"
    )
    db.commit()
    dest = (
        "/admin"
        if row["role"] == "ADMIN"
        else ("/faculty" if row["role"] == "FACULTY" else "/dashboard")
    )
    return jsonify({"ok": True, "role": row["role"], "redirect": dest})


@api_bp.post("/admin/login")
def admin_login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        _audit(
            db,
            "LOGIN_FAILED",
            "FAILED",
            user=row if row else None,
            details="Failed Admin Portal login attempt",
        )
        db.commit()
        return jsonify({"error": "Invalid administrator credentials."}), 401
    if row["role"] != "ADMIN" or row["account_status"] != "ACTIVE":
        _audit(
            db,
            "LOGIN_FAILED",
            "FAILED",
            user=row,
            details="Unauthorized non-admin attempted Admin Portal login",
        )
        db.commit()
        return (
            jsonify(
                {
                    "error": "This portal is restricted to active Master Administrator accounts only."
                }
            ),
            403,
        )
    session.clear()
    session["user_id"] = row["id"]
    session["version"] = row["session_version"]
    _audit(
        db, "LOGIN_SUCCESS", "SUCCESS", user=row, details="Signed in to Admin Portal"
    )
    db.commit()
    return jsonify({"ok": True, "role": "ADMIN", "redirect": "/admin"})


@api_bp.post("/auth/register-student")
def register_student():
    d = request.get_json(silent=True) or {}
    name = str(d.get("name") or "").strip()
    reg_no = str(d.get("reg_no") or "").strip().upper()
    dept = str(d.get("branch") or d.get("department") or "CSE").strip().upper()
    year = str(d.get("year") or "2").strip()
    section = str(d.get("section") or "A").strip().upper()
    sem = str(d.get("semester") or "4").strip()
    email = str(d.get("email") or "").strip().lower()
    mobile = str(d.get("mobile") or "").strip()
    pw = str(d.get("password") or "")
    cpw = str(d.get("confirm_password") or "")
    if len(name) < 2:
        return jsonify({"error": "Full name is required."}), 400
    if not reg_no:
        return jsonify({"error": "Registration Number is required."}), 400
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return jsonify({"error": "Enter a valid Email ID."}), 400
    if not re.match(r"^[0-9+\-\s]{7,15}$", mobile):
        return jsonify({"error": "Enter a valid Mobile Number."}), 400
    if not 10 <= len(pw) <= 128:
        return jsonify({"error": "Password must be 10 to 128 characters."}), 400
    if pw != cpw:
        return (
            jsonify({"error": "Create Password and Confirm Password do not match."}),
            400,
        )
    db = get_db()
    if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
        return jsonify({"error": "Email already registered."}), 409
    uid = new_id("usr")
    db.execute(
        """INSERT INTO users (id, name, email, password_hash, role, roll_no, mobile, department, semester, year, section, account_status, created_at)
           VALUES (?, ?, ?, ?, 'STUDENT', ?, ?, ?, ?, ?, ?, 'PENDING', ?)""",
        (
            uid,
            name,
            email,
            hash_password(pw),
            reg_no,
            mobile,
            dept,
            sem,
            year,
            section,
            now_iso(),
        ),
    )
    _audit(
        db,
        "STUDENT_SIGNUP",
        "INFO",
        user={
            "id": uid,
            "role": "STUDENT",
            "department": dept,
            "roll_no": reg_no,
            "name": name,
        },
        details=f"Student registration submitted (Year {year}, {dept}-{section}, Sem {sem}) — awaiting faculty approval",
    )
    db.commit()
    send_welcome_email(email, name, "STUDENT", reg_no)
    return (
        jsonify(
            {
                "ok": True,
                "pending": True,
                "message": "Student registration submitted! A faculty member must approve your account before you can sign in.",
            }
        ),
        201,
    )


@api_bp.post("/auth/register-faculty")
def register_faculty():
    d = request.get_json(silent=True) or {}
    name = str(d.get("name") or "").strip()
    fac_id_code = str(d.get("faculty_id") or d.get("reg_no") or "").strip().upper()
    dept = str(d.get("department") or "CSE").strip().upper()
    email = str(d.get("email") or "").strip().lower()
    mobile = str(d.get("mobile") or "").strip()
    pw = str(d.get("password") or "")
    cpw = str(d.get("confirm_password") or "")
    if len(name) < 2:
        return jsonify({"error": "Full name is required."}), 400
    if len(fac_id_code) < 2:
        return jsonify({"error": "Unique Faculty ID is required."}), 400
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return jsonify({"error": "Enter a valid Email ID."}), 400
    if not re.match(r"^[0-9+\-\s]{7,15}$", mobile):
        return jsonify({"error": "Enter a valid Mobile Number."}), 400
    if not 10 <= len(pw) <= 128:
        return jsonify({"error": "Password must be 10 to 128 characters."}), 400
    if pw != cpw:
        return jsonify({"error": "Password and Confirm Password do not match."}), 400
    db = get_db()
    if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
        return jsonify({"error": "Email already registered."}), 409
    if db.execute(
        "SELECT id FROM users WHERE UPPER(roll_no)=?", (fac_id_code,)
    ).fetchone():
        return jsonify({"error": "This Faculty ID is already registered."}), 409
    uid = new_id("usr")
    db.execute(
        """INSERT INTO users (id, name, email, password_hash, role, roll_no, mobile, department, semester, account_status, created_at)
           VALUES (?, ?, ?, ?, 'FACULTY', ?, ?, ?, '-', 'PENDING', ?)""",
        (uid, name, email, hash_password(pw), fac_id_code, mobile, dept, now_iso()),
    )
    _audit(
        db,
        "FACULTY_SIGNUP",
        "INFO",
        user={
            "id": uid,
            "role": "FACULTY",
            "department": dept,
            "roll_no": fac_id_code,
            "name": name,
        },
        details="Requested Faculty/Staff account approval",
    )
    db.commit()
    send_welcome_email(email, name, "FACULTY", fac_id_code)
    return (
        jsonify(
            {
                "ok": True,
                "pending": True,
                "message": "Faculty/Staff registration submitted! The Master Administrator must approve your account before you can sign in.",
            }
        ),
        201,
    )


@api_bp.post("/auth/forgot-password")
def forgot_password():
    d = request.get_json(silent=True) or {}
    email = str(d.get("email") or "").strip().lower()
    if not email:
        return jsonify({"error": "Please enter your registered Email ID."}), 400
    db = get_db()
    u = db.execute(
        "SELECT id, name, email, role, department, roll_no FROM users WHERE email=?",
        (email,),
    ).fetchone()
    if u:
        otp = f"{secrets.randbelow(900000) + 100000}"
        exp = (
            (datetime.now(timezone.utc) + timedelta(minutes=15))
            .isoformat()
            .replace("+00:00", "Z")
        )
        db.execute(
            "UPDATE password_resets SET used=1 WHERE user_id=? AND used=0", (u["id"],)
        )
        db.execute(
            "INSERT INTO password_resets (id, user_id, email, otp_code, attempts, expires_at, used, created_at) VALUES (?, ?, ?, ?, 0, ?, 0, ?)",
            (
                new_id("rst"),
                u["id"],
                u["email"],
                _otp_digest(u["id"], otp),
                exp,
                now_iso(),
            ),
        )
        _audit(
            db,
            "PASSWORD_RESET_REQUESTED",
            "INFO",
            user=u,
            details="Requested password reset OTP",
        )
        db.commit()
        send_password_reset_otp(u["email"], u["name"], otp)
    return jsonify(
        {
            "ok": True,
            "message": "If the account exists and mail is configured, check your inbox for a code valid for 15 minutes.",
        }
    )


@api_bp.post("/auth/reset-password")
def reset_password():
    d = request.get_json(silent=True) or {}
    email = str(d.get("email") or "").strip().lower()
    otp = str(d.get("otp") or "").strip()
    pw = str(d.get("new_password") or "")
    cpw = str(d.get("confirm_password") or "")
    if not email or not otp:
        return jsonify({"error": "Email and 6-digit OTP are required."}), 400
    if len(pw) < 10 or len(pw) > 128:
        return jsonify({"error": "New password must be 10-128 characters."}), 400
    if pw != cpw:
        return jsonify({"error": "Passwords do not match."}), 400
    db = get_db()
    u = db.execute(
        "SELECT id, name, email, role, department, roll_no FROM users WHERE email=?",
        (email,),
    ).fetchone()
    if not u:
        return jsonify({"error": "Invalid email or OTP."}), 400
    row = db.execute(
        "SELECT * FROM password_resets WHERE user_id=? AND used=0 ORDER BY created_at DESC LIMIT 1",
        (u["id"],),
    ).fetchone()
    if not row:
        return jsonify({"error": "Invalid email or OTP."}), 400
    exp = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
    if datetime.now(timezone.utc) > exp:
        db.execute("UPDATE password_resets SET used=1 WHERE id=?", (row["id"],))
        db.commit()
        return jsonify({"error": "OTP has expired. Please request a new one."}), 400
    if not hmac.compare_digest(row["otp_code"], _otp_digest(u["id"], otp)):
        new_att = int(row["attempts"] or 0) + 1
        db.execute(
            "UPDATE password_resets SET attempts=?, used=? WHERE id=?",
            (new_att, 1 if new_att >= 5 else 0, row["id"]),
        )
        db.commit()
        if new_att >= 5:
            return (
                jsonify(
                    {"error": "Too many failed OTP attempts. Please request a new OTP."}
                ),
                400,
            )
        return jsonify({"error": "Invalid email or OTP."}), 400
    if not db.execute(
        "UPDATE password_resets SET used=1 WHERE id=? AND used=0", (row["id"],)
    ).rowcount:
        return jsonify({"error": "Code already used."}), 400
    db.execute(
        "UPDATE users SET session_version=session_version+1, password_hash=? WHERE id=?",
        (hash_password(pw), u["id"]),
    )
    db.execute("UPDATE password_resets SET used=1 WHERE id=?", (row["id"],))
    _audit(
        db,
        "PASSWORD_RESET_COMPLETED",
        "SUCCESS",
        user=u,
        details="Password updated via OTP reset",
    )
    db.commit()
    return jsonify(
        {"ok": True, "message": "Password reset successfully! You can now sign in."}
    )


@api_bp.post("/auth/logout")
def logout():
    u = current_user()
    if u:
        db = get_db()
        _audit(db, "LOGOUT", "INFO", user=u, details="Signed out")
        db.commit()
    session.clear()
    return jsonify({"ok": True})


# ==================== EXAM START & IDE ====================
@api_bp.post("/exams/<exam_id>/start")
@api_login_required
def start_exam(exam_id: str):
    db = get_db()
    u = current_user()
    row = db.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
    if not row or row["status"] != "PUBLISHED":
        return jsonify({"error": "Exam is not currently published."}), 400
    if not exam_matches_user(dict(row), u):
        return (
            jsonify(
                {"error": "This exam is not assigned to your department or semester."}
            ),
            403,
        )
    if is_mobile_request() and u["role"] == "STUDENT":
        _audit(
            db,
            "EXAM_BLOCKED_MOBILE",
            "FAILED",
            user=u,
            details=f"Blocked mobile attempt on exam: {row['title']}",
        )
        db.commit()
        return (
            jsonify(
                {
                    "error": "Exams can only be attempted on a Laptop or Desktop PC. Mobile devices (Android/iOS) are not permitted."
                }
            ),
            403,
        )
    state = schedule_state(dict(row))
    if state == "UPCOMING":
        return jsonify({"error": "This scheduled exam has not started yet."}), 400
    if state == "ENDED":
        return jsonify({"error": "This exam window has closed."}), 400

    existing = db.execute(
        "SELECT * FROM attempts WHERE archived=0 AND exam_id=? AND user_id=?",
        (exam_id, u["id"]),
    ).fetchone()
    if existing:
        if existing["status"] != "IN_PROGRESS":
            return jsonify({"error": "Attempt is already completed or locked."}), 403
        return jsonify({"attempt_id": existing["id"], "resumed": True})

    max_score = db.execute(
        "SELECT COALESCE(SUM(COALESCE(ep.points_override, p.points)),0) FROM exam_problems ep JOIN problems p ON p.id=ep.problem_id WHERE ep.exam_id=?",
        (exam_id,),
    ).fetchone()[0]
    now_dt = datetime.now(timezone.utc)
    expires_dt = now_dt + timedelta(minutes=int(row["duration_minutes"]))
    if row["end_at"]:
        expires_dt = min(
            expires_dt, datetime.fromisoformat(row["end_at"].replace("Z", "+00:00"))
        )
    att_id = new_id("att")
    ts = now_dt.isoformat().replace("+00:00", "Z")
    number = (
        1
        + db.execute(
            "SELECT COALESCE(MAX(attempt_number),0) FROM attempt_history WHERE exam_id=? AND user_id=?",
            (exam_id, u["id"]),
        ).fetchone()[0]
    )
    db.execute(
        """INSERT INTO attempts (attempt_number, id, exam_id, user_id, status, started_at, expires_at, violation_count, total_score, max_score, last_heartbeat_at)
           VALUES (?, ?, ?, ?, 'IN_PROGRESS', ?, ?, 0, 0, ?, ?)""",
        (
            number,
            att_id,
            exam_id,
            u["id"],
            ts,
            expires_dt.isoformat().replace("+00:00", "Z"),
            max_score,
            ts,
        ),
    )
    db.execute(
        """INSERT INTO proctor_events (id, attempt_id, exam_id, user_id, event_type, severity, counts_as_violation, details, created_at)
           VALUES (?, ?, ?, ?, 'EXAM_STARTED', 'INFO', 0, ?, ?)""",
        (
            new_id("ev"),
            att_id,
            exam_id,
            u["id"],
            f"Exam started (2 warnings allowed, lock on #{row['max_violations']}).",
            ts,
        ),
    )
    _audit(db, "EXAM_STARTED", "INFO", user=u, details=f"Started exam: {row['title']}")
    db.commit()
    return jsonify({"attempt_id": att_id, "resumed": False}), 201


@api_bp.put("/attempts/<attempt_id>/draft")
@api_login_required
def save_draft(attempt_id: str):
    db = get_db()
    u = current_user()
    att = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not att or att["user_id"] != u["id"]:
        return jsonify({"error": "Attempt not found."}), 404
    active, att = _ensure_attempt_active(db, att)
    if not active:
        return (
            jsonify(
                {"error": "Exam is locked or time expired.", "code": "ATTEMPT_LOCKED"}
            ),
            403,
        )
    d = request.get_json(silent=True) or {}
    pid = str(d.get("problem_id") or "")
    lang = str(d.get("language") or "python")
    if not _draft_allowed(db, att, d):
        return jsonify({"error": "Invalid draft for this exam."}), 422
    if not _lock_active(db, attempt_id):
        return jsonify({"error": "Exam already locked."}), 403
    code = d["code"]
    ts = now_iso()
    db.execute(
        """INSERT INTO code_drafts (attempt_id, problem_id, language, code, updated_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(attempt_id, problem_id, language) DO UPDATE SET code=excluded.code, updated_at=excluded.updated_at""",
        (attempt_id, pid, lang, code, ts),
    )
    db.execute("UPDATE attempts SET last_heartbeat_at=? WHERE id=?", (ts, attempt_id))
    db.commit()
    return jsonify({"ok": True, "saved_at": ts})


@api_bp.post("/attempts/<attempt_id>/heartbeat")
@api_login_required
def heartbeat(attempt_id: str):
    db = get_db()
    u = current_user()
    att = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not att or att["user_id"] != u["id"]:
        return jsonify({"error": "Attempt not found."}), 404
    d = request.get_json(silent=True) or {}
    ts = now_iso()
    if att["status"] == "IN_PROGRESS":
        exp = datetime.fromisoformat(att["expires_at"].replace("Z", "+00:00"))
        if datetime.now(timezone.utc) >= exp:
            fin = _finalize_attempt(
                db,
                attempt_id,
                "AUTO_SUBMITTED_TIME",
                "Time limit expired.",
                "TIME_EXPIRED",
                "WARN",
            )
            return jsonify({"status": fin["status"]})
        cam = str(d.get("cam_status") or att["cam_status"]).upper()
        mic = str(d.get("mic_status") or att["mic_status"]).upper()
        db.execute(
            "UPDATE attempts SET last_heartbeat_at=?, cam_status=?, mic_status=? WHERE id=?",
            (ts, cam, mic, attempt_id),
        )
        db.commit()
    return jsonify({"status": att["status"], "violation_count": att["violation_count"]})


@api_bp.post("/attempts/<attempt_id>/run")
@api_login_required
def run_exam_code(attempt_id: str):
    db = get_db()
    u = current_user()
    att = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not att or att["user_id"] != u["id"]:
        return jsonify({"error": "Attempt not found."}), 404
    active, att = _ensure_attempt_active(db, att)
    if not active:
        return (
            jsonify(
                {"error": "Exam is locked or time expired.", "code": "ATTEMPT_LOCKED"}
            ),
            403,
        )
    d = request.get_json(silent=True) or {}
    pid = str(d.get("problem_id") or "")
    p = db.execute(
        "SELECT p.* FROM exam_problems ep JOIN problems p ON p.id=ep.problem_id WHERE ep.exam_id=? AND ep.problem_id=?",
        (att["exam_id"], pid),
    ).fetchone()
    if not p:
        return jsonify({"error": "Problem not found in exam."}), 404
    lang = "sql" if p["problem_type"] == "SQL" else str(d.get("language") or "python")
    if p["problem_type"] != "SQL" and lang not in ("python", "java"):
        return jsonify({"error": "Select Python or Java."}), 422
    code = str(d.get("code") or "")
    if d.get("custom_input") is not None and p["problem_type"] != "SQL":
        cases = [
            {
                "input": str(d["custom_input"]),
                "expected_output": "",
                "is_sample": 1,
                "skipCompare": True,
                "weight": 1,
            }
        ]
    else:
        cases = [
            dict(tc)
            for tc in db.execute(
                "SELECT * FROM test_cases WHERE problem_id=? AND is_sample=1 ORDER BY sort_order",
                (pid,),
            ).fetchall()
        ]
    close_db()
    res = execute_against_cases(
        lang, code, cases, p["time_limit_ms"], 0, p["sql_schema"] or ""
    )
    return jsonify({"run": res})


@api_bp.post("/attempts/<attempt_id>/submit-code")
@api_login_required
def submit_exam_code(attempt_id: str):
    db = get_db()
    u = current_user()
    att = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not att or att["user_id"] != u["id"]:
        return jsonify({"error": "Attempt not found."}), 404
    active, att = _ensure_attempt_active(db, att)
    if not active:
        return (
            jsonify(
                {"error": "Exam is locked or time expired.", "code": "ATTEMPT_LOCKED"}
            ),
            403,
        )
    d = request.get_json(silent=True) or {}
    pid = str(d.get("problem_id") or "")
    p = db.execute(
        "SELECT p.*, ep.points_override FROM exam_problems ep JOIN problems p ON p.id=ep.problem_id WHERE ep.exam_id=? AND ep.problem_id=?",
        (att["exam_id"], pid),
    ).fetchone()
    if not p:
        return jsonify({"error": "Problem not found."}), 404
    lang = "sql" if p["problem_type"] == "SQL" else str(d.get("language") or "python")
    if p["problem_type"] != "SQL" and lang not in ("python", "java"):
        return jsonify({"error": "Select Python or Java."}), 422
    code = str(d.get("code") or "")
    max_pts = p["points_override"] if p["points_override"] is not None else p["points"]
    tcs = [
        dict(tc)
        for tc in db.execute(
            "SELECT * FROM test_cases WHERE problem_id=? ORDER BY sort_order", (pid,)
        ).fetchall()
    ]
    close_db()
    res = execute_against_cases(
        lang, code, tcs, p["time_limit_ms"], max_pts, p["sql_schema"] or ""
    )
    db = get_db()
    if not _lock_active(db, attempt_id):
        return (
            jsonify({"error": "Exam locked while grading.", "code": "ATTEMPT_LOCKED"}),
            403,
        )
    taken = max(0, int(d.get("time_taken_sec") or 0))
    ts = now_iso()
    db.execute(
        """INSERT INTO submissions (id, attempt_id, exam_id, problem_id, user_id, language, code, status,
           passed_count, total_count, score, max_score, execution_ms, time_taken_sec, results_json, is_auto_graded, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?)""",
        (
            new_id("sub"),
            attempt_id,
            att["exam_id"],
            pid,
            u["id"],
            lang,
            code,
            res["overallStatus"],
            res["passedCount"],
            res["totalCount"],
            res["score"],
            max_pts,
            res["totalTimeMs"],
            taken,
            ts,
        ),
    )
    total = _compute_attempt_score(db, attempt_id)
    db.execute("UPDATE attempts SET total_score=? WHERE id=?", (total, attempt_id))
    db.commit()
    return jsonify(
        {
            "submission": {
                **res,
                "status": res["overallStatus"],
                "passed_count": res["passedCount"],
                "total_count": res["totalCount"],
                "max_score": max_pts,
                "execution_ms": res["totalTimeMs"],
                "time_taken_sec": taken,
            },
            "total_score": total,
        }
    )


@api_bp.post("/attempts/<attempt_id>/violation")
@api_login_required
def report_violation(attempt_id: str):
    db = get_db()
    u = current_user()
    att = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not att or att["user_id"] != u["id"]:
        return jsonify({"error": "Attempt not found."}), 404
    d = request.get_json(silent=True) or {}
    if not d and request.data:
        try:
            d = json.loads(request.data.decode("utf-8"))
        except Exception:
            d = {}
    ev_type = str(d.get("type") or "TAB_SWITCH").upper()[:40]
    details = str(d.get("details") or "")[:400]

    # Save attached draft before locking
    draft = d.get("draft")
    active, current = _ensure_attempt_active(db, att)
    if not active or not _lock_active(db, attempt_id):
        return jsonify({"locked": True, "terminated": True, "attempt": dict(current)})
    att = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if _draft_allowed(db, att, draft):
        db.execute(
            """INSERT INTO code_drafts (attempt_id, problem_id, language, code, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(attempt_id, problem_id, language) DO UPDATE SET code=excluded.code, updated_at=excluded.updated_at""",
            (
                attempt_id,
                draft["problem_id"],
                draft.get("language", "python"),
                draft["code"][:100000],
                now_iso(),
            ),
        )

    if att["status"] != "IN_PROGRESS":
        return jsonify({"locked": True, "terminated": True, "attempt": dict(att)})

    exam = db.execute("SELECT * FROM exams WHERE id=?", (att["exam_id"],)).fetchone()
    counts = 1 if (exam["proctoring_enabled"] and ev_type in _COUNTING_EVENTS) else 0
    if counts:
        prev = db.execute(
            "SELECT created_at FROM proctor_events WHERE attempt_id=? AND counts_as_violation=1 ORDER BY created_at DESC LIMIT 1",
            (attempt_id,),
        ).fetchone()
        if prev:
            prev_dt = datetime.fromisoformat(prev["created_at"].replace("Z", "+00:00"))
            if (datetime.now(timezone.utc) - prev_dt).total_seconds() < 1.5:
                counts = 0

    ts = now_iso()
    sev = (
        "CRITICAL"
        if counts
        else ("WARN" if "NOISE" in ev_type or "ATTEMPT" in ev_type else "INFO")
    )
    db.execute(
        """INSERT INTO proctor_events (id, attempt_id, exam_id, user_id, event_type, severity, counts_as_violation, details, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            new_id("ev"),
            attempt_id,
            exam["id"],
            u["id"],
            ev_type,
            sev,
            counts,
            details or ev_type,
            ts,
        ),
    )
    if ev_type == "MIC_NOISE_ALERT":
        db.execute(
            "UPDATE attempts SET noise_alerts = noise_alerts + 1 WHERE id=?",
            (attempt_id,),
        )
    new_cnt = att["violation_count"]
    if counts:
        new_cnt += 1
        db.execute(
            "UPDATE attempts SET violation_count=? WHERE id=?", (new_cnt, attempt_id)
        )
        _audit(
            db,
            "VIOLATION_TRIGGERED",
            "FAILED",
            user=u,
            details=f"{ev_type} ({new_cnt}/{exam['max_violations'] or 3}) on exam {exam['title']}",
        )
    max_v = int(exam["max_violations"] or 3)
    if exam["proctoring_enabled"] and counts and new_cnt >= max_v:
        reason = f"Auto-submitted & locked: {ev_type.replace('_', ' ')} ({new_cnt}/{max_v} violations)."
        fin = _finalize_attempt(
            db, attempt_id, "CANCELLED_VIOLATION", reason, "EXAM_CANCELLED", "CRITICAL"
        )
        _audit(
            db,
            "EXAM_AUTO_SUBMITTED",
            "FAILED",
            user=u,
            details=f"Locked on {new_cnt}/{max_v} violations: {exam['title']}",
        )
        db.commit()
        return jsonify(
            {
                "locked": True,
                "terminated": True,
                "violation_count": new_cnt,
                "max_violations": max_v,
                "remaining_warnings": 0,
                "attempt": fin,
            }
        )

    db.commit()
    return jsonify(
        {
            "locked": False,
            "terminated": False,
            "counted": bool(counts),
            "violation_count": new_cnt,
            "max_violations": max_v,
            "remaining_warnings": max(0, max_v - new_cnt - 1),
        }
    )


@api_bp.post("/attempts/<attempt_id>/finish")
@api_login_required
def finish_exam(attempt_id: str):
    db = get_db()
    u = current_user()
    att = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not att or att["user_id"] != u["id"]:
        return jsonify({"error": "Attempt not found."}), 404
    active, current = _ensure_attempt_active(db, att)
    if not active:
        return jsonify({"attempt": dict(current)})
    fin = _finalize_attempt(
        db,
        attempt_id,
        "SUBMITTED",
        "Submitted manually by student.",
        "EXAM_SUBMITTED",
        "INFO",
    )
    _audit(
        db,
        "EXAM_SUBMITTED",
        "SUCCESS",
        user=u,
        details=f"Submission received for {attempt_id}",
    )
    db.commit()
    return jsonify({"attempt": fin})


@api_bp.post("/attempts/<attempt_id>/request-retest")
@api_login_required
def request_retest(attempt_id: str):
    db = get_db()
    u = current_user()
    att = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not att or att["user_id"] != u["id"]:
        return jsonify({"error": "Attempt not found."}), 404
    if att["archived"] or att["status"] in ("IN_PROGRESS", "GRADING"):
        return jsonify({"error": "Cannot request a retest while exam is running."}), 400
    d = request.get_json(silent=True) or {}
    reason = str(d.get("reason") or "").strip()
    if len(reason) < 5:
        return (
            jsonify({"error": "Please provide a brief reason (min 5 characters)."}),
            400,
        )
    if db.execute(
        "SELECT id FROM retest_requests WHERE exam_id=? AND user_id=? AND status='PENDING'",
        (att["exam_id"], u["id"]),
    ).fetchone():
        return jsonify({"error": "A pending retest request already exists."}), 409
    rid = new_id("rt")
    db.execute(
        """INSERT INTO retest_requests (id, exam_id, attempt_id, user_id, reason, status, previous_status, previous_score, max_score, previous_violations, created_at)
           VALUES (?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?, ?)""",
        (
            rid,
            att["exam_id"],
            att["id"],
            u["id"],
            reason[:600],
            att["status"],
            att["total_score"],
            att["max_score"],
            att["violation_count"],
            now_iso(),
        ),
    )
    _audit(
        db,
        "RETEST_REQUESTED",
        "INFO",
        user=u,
        details=f"Requested retest for exam {att['exam_id']}",
    )
    db.commit()
    return jsonify({"ok": True, "id": rid}), 201


# ==================== PRACTICE ARENA ====================
@api_bp.post("/practice/<problem_id>/run")
@api_login_required
def practice_run(problem_id: str):
    db = get_db()
    p = db.execute(
        "SELECT * FROM problems WHERE id=? AND is_practice_visible=1", (problem_id,)
    ).fetchone()
    if not p:
        return jsonify({"error": "Problem not found."}), 404
    d = request.get_json(silent=True) or {}
    lang = "sql" if p["problem_type"] == "SQL" else str(d.get("language") or "python")
    if p["problem_type"] != "SQL" and lang not in ("python", "java"):
        return jsonify({"error": "Select Python or Java."}), 422
    code = str(d.get("code") or "")
    if d.get("custom_input") is not None and p["problem_type"] != "SQL":
        cases = [
            {
                "input": str(d["custom_input"]),
                "expected_output": "",
                "is_sample": 1,
                "skipCompare": True,
                "weight": 1,
            }
        ]
    else:
        cases = [
            dict(tc)
            for tc in db.execute(
                "SELECT * FROM test_cases WHERE problem_id=? AND is_sample=1 ORDER BY sort_order",
                (problem_id,),
            ).fetchall()
        ]
    close_db()
    res = execute_against_cases(
        lang, code, cases, p["time_limit_ms"], 0, p["sql_schema"] or ""
    )
    return jsonify({"run": res})


@api_bp.post("/practice/<problem_id>/submit")
@api_login_required
def practice_submit(problem_id: str):
    db = get_db()
    u = current_user()
    p = db.execute(
        "SELECT * FROM problems WHERE id=? AND is_practice_visible=1", (problem_id,)
    ).fetchone()
    if not p:
        return jsonify({"error": "Problem not found."}), 404
    d = request.get_json(silent=True) or {}
    lang = "sql" if p["problem_type"] == "SQL" else str(d.get("language") or "python")
    if p["problem_type"] != "SQL" and lang not in ("python", "java"):
        return jsonify({"error": "Select Python or Java."}), 422
    code = str(d.get("code") or "")
    taken = max(0, min(86400, int(d.get("time_taken_sec") or 0)))
    tcs = [
        dict(tc)
        for tc in db.execute(
            "SELECT * FROM test_cases WHERE problem_id=? ORDER BY sort_order",
            (problem_id,),
        ).fetchall()
    ]
    close_db()
    res = execute_against_cases(
        lang, code, tcs, p["time_limit_ms"], p["points"], p["sql_schema"] or ""
    )
    db = get_db()
    sid = new_id("sub")
    ts = now_iso()
    db.execute(
        """INSERT INTO submissions (id, attempt_id, exam_id, problem_id, user_id, language, code, status,
           passed_count, total_count, score, max_score, execution_ms, time_taken_sec, results_json, is_auto_graded, created_at)
           VALUES (?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 0, ?)""",
        (
            sid,
            problem_id,
            u["id"],
            lang,
            code,
            res["overallStatus"],
            res["passedCount"],
            res["totalCount"],
            res["score"],
            p["points"],
            res["totalTimeMs"],
            taken,
            ts,
        ),
    )
    _audit(
        db,
        "PROBLEM_SUBMITTED",
        "SUCCESS" if res["overallStatus"] == "ACCEPTED" else "INFO",
        user=u,
        details=f"{p['title']} ({lang.upper()}): {res['overallStatus']} ({res['passedCount']}/{res['totalCount']})",
    )
    db.commit()
    return jsonify(
        {
            "submission": {
                **res,
                "id": sid,
                "language": lang,
                "code": code,
                "status": res["overallStatus"],
                "passed_count": res["passedCount"],
                "total_count": res["totalCount"],
                "max_score": p["points"],
                "execution_ms": res["totalTimeMs"],
                "time_taken_sec": taken,
                "created_at": ts,
            }
        }
    )


@api_bp.get("/practice/<problem_id>/leaderboard")
@api_login_required
def practice_leaderboard(problem_id: str):
    db = get_db()
    u = current_user()
    from ..ranking import ranked

    sorted_rows = ranked(db, u["id"], problem_id)
    board = []
    my_rank = None
    for r in sorted_rows:
        is_me = r["user_id"] == u["id"]
        entry = {
            "rank": r["position"],
            "display_id": "You" if is_me else anon_label(r["user_id"]),
            "is_me": is_me,
            "department": r["department"],
            "language": r["language"],
            "time_taken_sec": r["time_taken_sec"] or 0,
            "execution_ms": r["execution_ms"],
            "created_at": r["created_at"],
        }
        board.append(entry)
        if is_me:
            my_rank = entry
    return jsonify(
        {
            "leaderboard": board[:10],
            "my_rank": my_rank,
            "total_solvers": sorted_rows[0]["solvers"] if sorted_rows else 0,
        }
    )


# ==================== FACULTY / ADMIN ====================
@api_bp.post("/faculty/exams/quick-build")
@api_faculty_required
def quick_build_exam():
    db = get_db()
    u = current_user()
    d = request.get_json(silent=True) or {}
    if (
        not isinstance(d.get("problem_ids", []), list)
        or len(d.get("problem_ids", [])) > 100
        or not all(isinstance(x, str) for x in d.get("problem_ids", []))
    ):
        return jsonify({"error": "Select up to 100 valid questions."}), 422
    pids = list(dict.fromkeys(d.get("problem_ids") or []))
    if not pids:
        return jsonify({"error": "Select at least 1 question."}), 400
    probs = [
        db.execute("SELECT * FROM problems WHERE id=?", (pid,)).fetchone()
        for pid in pids
    ]
    probs = [p for p in probs if p]
    if len(probs) != len(pids) or any(
        not db.execute(
            "SELECT 1 FROM test_cases WHERE problem_id=? LIMIT 1", (i,)
        ).fetchone()
        for i in pids
    ):
        return (
            jsonify({"error": "Each selected problem must exist and have test cases."}),
            422,
        )
    if not probs:
        return jsonify({"error": "Selected problems not found."}), 400

    has_dsa = any(p["problem_type"] == "DSA" for p in probs)
    has_sql = any(p["problem_type"] == "SQL" for p in probs)
    langs = (["python", "java"] if has_dsa else []) + (["sql"] if has_sql else [])
    total_pts = sum(int(p["points"]) for p in probs)
    title = (
        str(d.get("title") or "").strip()
        or f"College {'DSA + SQL' if has_dsa and has_sql else ('SQL' if has_sql else 'Python/Java DSA')} Test ({len(probs)} Qs)"
    )
    raw_duration = str(d.get("duration_minutes", min(240, max(30, len(probs) * 15))))
    if not re.fullmatch(r"[0-9]{1,3}", raw_duration) or not 10 <= int(raw_duration) <= 240:
        return jsonify({"error": "Duration must be 10 to 240 whole minutes."}), 422
    duration = int(raw_duration)
    max_v = 3
    start_at = d.get("start_at") or None
    end_at = d.get("end_at") or None

    def instant(value):
        if not value:
            return None
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
        return (
            dt.astimezone(timezone.utc)
            .isoformat(timespec="microseconds")
            .replace("+00:00", "Z")
        )

    start_at, end_at = instant(start_at), instant(end_at)
    if start_at and end_at and end_at <= start_at:
        return jsonify({"error": "End must follow start."}), 422

    target_dept = str(d.get("target_dept") or "ALL").upper().strip() or "ALL"
    target_sem = str(d.get("target_semester") or "ALL").upper().strip() or "ALL"
    eid = new_id("exam")
    ts = now_iso()
    db.execute(
        """INSERT INTO exams (id, title, description, instructions, duration_minutes, start_at, end_at, status,
           allowed_languages_json, proctoring_enabled, max_violations, require_fullscreen, require_camera, require_mic,
           block_copy_paste, block_devtools, show_leaderboard, show_results, target_dept, target_semester, created_by, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'PUBLISHED', ?, 1, ?, 1, ?, ?, 1, 1, ?, 1, ?, ?, ?, ?, ?)""",
        (
            eid,
            title,
            f"Scheduled test ({len(probs)} questions · {total_pts} marks).",
            f"You receive {max_v - 1} warning(s); violation #{max_v} auto-submits and locks the exam.",
            duration,
            start_at,
            end_at,
            json.dumps(langs),
            max_v,
            1 if d.get("require_camera", True) else 0,
            1 if d.get("require_mic", True) else 0,
            1 if d.get("show_leaderboard", False) else 0,
            target_dept,
            target_sem,
            u["id"],
            ts,
            ts,
        ),
    )
    for i, p in enumerate(probs):
        db.execute(
            "INSERT INTO exam_problems VALUES (?, ?, NULL, ?)", (eid, p["id"], i)
        )
    _audit(
        db,
        "EXAM_CREATED",
        "SUCCESS",
        user=u,
        details=f"Published exam: {title} ({len(probs)} Qs)",
    )
    db.commit()
    return (
        jsonify(
            {
                "ok": True,
                "exam_id": eid,
                "title": title,
                "total_points": total_pts,
                "max_violations": max_v,
            }
        ),
        201,
    )


@api_bp.delete("/faculty/exams/<exam_id>")
@api_faculty_required
def delete_exam(exam_id: str):
    db = get_db()
    u = current_user()
    row = db.execute("SELECT title FROM exams WHERE id=?", (exam_id,)).fetchone()
    if (
        db.execute(
            "SELECT 1 FROM attempts WHERE exam_id=? LIMIT 1", (exam_id,)
        ).fetchone()
        or db.execute(
            "SELECT 1 FROM attempt_history WHERE exam_id=? LIMIT 1", (exam_id,)
        ).fetchone()
    ):
        return (
            jsonify({"error": "This exam has attempt records and cannot be deleted."}),
            409,
        )
    db.execute("DELETE FROM exams WHERE id=?", (exam_id,))
    _audit(
        db,
        "EXAM_DELETED",
        "INFO",
        user=u,
        details=f"Deleted exam: {row['title'] if row else exam_id}",
    )
    db.commit()
    return jsonify({"ok": True})


@api_bp.post("/faculty/problems")
@api_faculty_required
def create_problem():
    db = get_db()
    u = current_user()
    d = request.get_json(silent=True) or {}
    title = str(d.get("title") or "").strip()
    if not title:
        return jsonify({"error": "Problem title is required."}), 400
    ptype = "SQL" if d.get("problem_type") == "SQL" else "DSA"
    diff = (
        d.get("difficulty")
        if d.get("difficulty") in ("Easy", "Medium", "Hard")
        else "Medium"
    )
    topic = str(d.get("topic") or "Algorithms").strip()
    sql_schema = str(d.get("sql_schema") or "")
    if not _valid_cases(d.get("test_cases")):
        return jsonify({"error": "Add 1–50 tests with expected output."}), 422
    starter = auto_generate_starter(ptype, title, topic, sql_schema)
    pid = new_id("prob")
    slug = f"{_slugify(title)}-{pid[-4:]}"
    ts = now_iso()
    db.execute(
        """INSERT INTO problems (id, title, slug, problem_type, difficulty, topic, points, time_limit_ms,
           description, input_format, output_format, constraints, sql_schema, starter_code_json,
           is_practice_visible, created_by, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, 4000, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            pid,
            title,
            slug,
            ptype,
            diff,
            topic,
            max(1, int(d.get("points") or 20)),
            str(d.get("description") or ""),
            str(d.get("input_format") or ""),
            str(d.get("output_format") or ""),
            str(d.get("constraints") or ""),
            sql_schema,
            json.dumps(starter),
            int(d.get("is_practice_visible") is True),
            u["id"],
            ts,
            ts,
        ),
    )
    for i, tc in enumerate(d.get("test_cases") or []):
        db.execute(
            "INSERT INTO test_cases (id, problem_id, input, expected_output, is_sample, explanation, weight, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id("tc"),
                pid,
                str(tc.get("input") or ""),
                str(tc.get("expected_output") or ""),
                1 if tc.get("is_sample") else 0,
                str(tc.get("explanation") or ""),
                max(1, int(tc.get("weight") or 1)),
                i,
            ),
        )
    _audit(
        db,
        "PROBLEM_CREATED",
        "SUCCESS",
        user=u,
        details=f"Created problem: {title} ({ptype}/{diff})",
    )
    db.commit()
    return jsonify({"ok": True, "id": pid, "starter_code": starter}), 201


@api_bp.get("/faculty/problems/<problem_id>")
@api_faculty_required
def get_problem_detail(problem_id: str):
    db = get_db()
    row = db.execute("SELECT * FROM problems WHERE id=?", (problem_id,)).fetchone()
    if not row:
        return jsonify({"error": "Problem not found."}), 404
    p = dict(row)
    p["test_cases"] = [
        dict(tc)
        for tc in db.execute(
            "SELECT id, input, expected_output, is_sample, explanation, weight FROM test_cases WHERE problem_id=? ORDER BY sort_order",
            (problem_id,),
        ).fetchall()
    ]
    return jsonify({"problem": p})


@api_bp.put("/faculty/problems/<problem_id>")
@api_faculty_required
def update_problem(problem_id: str):
    db = get_db()
    existing = db.execute("SELECT * FROM problems WHERE id=?", (problem_id,)).fetchone()
    if not existing:
        return jsonify({"error": "Problem not found."}), 404
    if db.execute(
        "SELECT 1 FROM exam_problems WHERE problem_id=? LIMIT 1", (problem_id,)
    ).fetchone():
        return (
            jsonify(
                {"error": "Published exam question is frozen. Create a new version."}
            ),
            409,
        )
    d = request.get_json(silent=True) or {}
    if "test_cases" in d and not _valid_cases(d["test_cases"]):
        return jsonify({"error": "Provide expected output for each test."}), 422
    title = str(d.get("title") or existing["title"]).strip()
    ptype = "SQL" if d.get("problem_type") == "SQL" else "DSA"
    diff = (
        d.get("difficulty")
        if d.get("difficulty") in ("Easy", "Medium", "Hard")
        else "Medium"
    )
    topic = str(d.get("topic") or "Algorithms").strip()
    sql_schema = str(d.get("sql_schema") or "")
    starter = auto_generate_starter(ptype, title, topic, sql_schema)
    db.execute(
        """UPDATE problems SET title=?, problem_type=?, difficulty=?, topic=?, points=?, description=?,
           input_format=?, output_format=?, constraints=?, sql_schema=?, starter_code_json=?, is_practice_visible=?, updated_at=?
           WHERE id=?""",
        (
            title,
            ptype,
            diff,
            topic,
            max(1, int(d.get("points") or 20)),
            str(d.get("description") or ""),
            str(d.get("input_format") or ""),
            str(d.get("output_format") or ""),
            str(d.get("constraints") or ""),
            sql_schema,
            json.dumps(starter),
            int(bool(d.get("is_practice_visible", existing["is_practice_visible"]))),
            now_iso(),
            problem_id,
        ),
    )
    if isinstance(d.get("test_cases"), list):
        db.execute("DELETE FROM test_cases WHERE problem_id=?", (problem_id,))
        for i, tc in enumerate(d["test_cases"]):
            db.execute(
                "INSERT INTO test_cases (id, problem_id, input, expected_output, is_sample, explanation, weight, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id("tc"),
                    problem_id,
                    str(tc.get("input") or ""),
                    str(tc.get("expected_output") or ""),
                    1 if tc.get("is_sample") else 0,
                    str(tc.get("explanation") or ""),
                    max(1, int(tc.get("weight") or 1)),
                    i,
                ),
            )
    _audit(
        db,
        "PROBLEM_UPDATED",
        "INFO",
        user=current_user(),
        details=f"Updated problem: {title}",
    )
    db.commit()
    return jsonify({"ok": True, "starter_code": starter})


@api_bp.delete("/faculty/problems/<problem_id>")
@api_faculty_required
def delete_problem(problem_id: str):
    db = get_db()
    row = db.execute("SELECT title FROM problems WHERE id=?", (problem_id,)).fetchone()
    if db.execute(
        "SELECT 1 FROM exam_problems WHERE problem_id=? UNION ALL SELECT 1 FROM submissions WHERE problem_id=?",
        (problem_id, problem_id),
    ).fetchone():
        return jsonify({"error": "Referenced questions cannot be deleted."}), 409
    db.execute("DELETE FROM problems WHERE id=?", (problem_id,))
    _audit(
        db,
        "PROBLEM_DELETED",
        "INFO",
        user=current_user(),
        details=f"Deleted problem: {row['title'] if row else problem_id}",
    )
    db.commit()
    return jsonify({"ok": True})


# ---- LIVE MONITOR JSON FEED (5s Auto-Refresh + Audit Log Timeline) ----
@api_bp.get("/faculty/exams/<exam_id>/monitor-json")
@api_faculty_required
def monitor_json(exam_id: str):
    db = get_db()
    row = db.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
    if not row:
        return jsonify({"error": "Exam not found."}), 404
    by_attempt = {}
    for ev in db.execute(
        "SELECT e.attempt_id, e.event_type, e.severity, e.details, e.counts_as_violation, e.created_at FROM proctor_events e JOIN attempts a ON e.attempt_id=a.id WHERE a.archived=0 AND a.exam_id=? ORDER BY e.created_at",
        (exam_id,),
    ).fetchall():
        by_attempt.setdefault(ev["attempt_id"], []).append(dict(ev))
    attempts = []
    for r in db.execute(
        """SELECT a.*, u.department FROM attempts a JOIN users u ON u.id=a.user_id
           WHERE a.archived=0 AND a.exam_id=? ORDER BY a.started_at DESC""",
        (exam_id,),
    ).fetchall():
        a = dict(r)
        a["display_id"] = anon_label(a["user_id"])
        a["events"] = by_attempt.get(a["id"], [])
        a.pop("user_id", None)
        attempts.append(a)
    history = []
    for h in db.execute(
        "SELECT h.*, u.department FROM attempt_history h JOIN users u ON u.id=h.user_id WHERE h.exam_id=? ORDER BY h.archived_at DESC",
        (exam_id,),
    ).fetchall():
        hd = dict(h)
        hd["display_id"] = anon_label(hd["user_id"])
        hd.pop("user_id", None)
        history.append(hd)
    return jsonify(
        {
            "max_violations": row["max_violations"],
            "attempts": attempts,
            "history": history,
            "serverTime": now_iso(),
        }
    )


# ---- STUDENT ACCOUNT APPROVALS (FACULTY & ADMIN) ----
@api_bp.post("/faculty/student-approvals/<user_id>/approve")
@api_faculty_required
def approve_student_account(user_id: str):
    db = get_db()
    actor = current_user()
    target = db.execute(
        "SELECT id, name, email, role, department, roll_no FROM users WHERE id=? AND role='STUDENT'",
        (user_id,),
    ).fetchone()
    if not target:
        return jsonify({"error": "Student account not found."}), 404
    db.execute(
        "UPDATE users SET session_version=session_version+1, account_status='ACTIVE' WHERE id=? AND role='STUDENT'",
        (user_id,),
    )
    _audit(
        db,
        "STUDENT_APPROVED",
        "SUCCESS",
        user=actor,
        details=f"Approved student {actor_label_for_user(target['id'], target['role'], target['department'], target['roll_no'], target['name'])}",
    )
    db.commit()
    send_approval_email(
        target["email"], target["name"], "STUDENT", target["roll_no"] or target["id"]
    )
    return jsonify({"ok": True})


@api_bp.post("/faculty/student-approvals/<user_id>/reject")
@api_faculty_required
def reject_student_account(user_id: str):
    db = get_db()
    actor = current_user()
    target = db.execute(
        "SELECT id, role, department FROM users WHERE id=? AND role='STUDENT'",
        (user_id,),
    ).fetchone()
    if not target:
        return jsonify({"error": "Student account not found."}), 404
    db.execute(
        "UPDATE users SET session_version=session_version+1, account_status='REJECTED' WHERE id=? AND role='STUDENT'",
        (user_id,),
    )
    _audit(
        db,
        "STUDENT_REJECTED",
        "INFO",
        user=actor,
        details=f"Rejected student {actor_label_for_user(target['id'], target['role'], target['department'])}",
    )
    db.commit()
    return jsonify({"ok": True})


# ---- FACULTY ACCOUNT APPROVALS (ADMIN ONLY!) ----
@api_bp.post("/admin/approvals/faculty/<user_id>/approve")
@api_bp.post("/faculty/approvals/<user_id>/approve")
@api_admin_required
def approve_faculty_account(user_id: str):
    db = get_db()
    adm = current_user()
    target = db.execute(
        "SELECT id, name, email, role, department, roll_no FROM users WHERE id=? AND role='FACULTY'",
        (user_id,),
    ).fetchone()
    if not target:
        return jsonify({"error": "Faculty account not found."}), 404
    db.execute(
        "UPDATE users SET session_version=session_version+1, account_status='ACTIVE' WHERE id=? AND role='FACULTY'",
        (user_id,),
    )
    tlabel = actor_label_for_user(
        target["id"],
        target["role"],
        target["department"],
        target["roll_no"],
        target["name"],
    )
    _audit(
        db,
        "FACULTY_APPROVED",
        "SUCCESS",
        user=adm,
        details=f"Approved faculty account {tlabel}",
    )
    db.commit()
    send_approval_email(
        target["email"], target["name"], "FACULTY", target["roll_no"] or target["id"]
    )
    return jsonify({"ok": True})


@api_bp.post("/admin/approvals/faculty/<user_id>/reject")
@api_bp.post("/faculty/approvals/<user_id>/reject")
@api_admin_required
def reject_faculty_account(user_id: str):
    db = get_db()
    adm = current_user()
    target = db.execute(
        "SELECT id, role, department FROM users WHERE id=? AND role='FACULTY'",
        (user_id,),
    ).fetchone()
    if not target:
        return jsonify({"error": "Faculty account not found."}), 404
    db.execute(
        "UPDATE users SET session_version=session_version+1, account_status='REJECTED' WHERE id=? AND role='FACULTY'",
        (user_id,),
    )
    tlabel = actor_label_for_user(target["id"], target["role"], target["department"])
    _audit(
        db,
        "FACULTY_REJECTED",
        "INFO",
        user=adm,
        details=f"Rejected faculty account {tlabel}",
    )
    db.commit()
    return jsonify({"ok": True})


@api_bp.get("/admin/users/export-csv")
@api_admin_required
def admin_export_users_csv():
    db = get_db()
    adm = current_user()
    role_f = (request.args.get("role") or "").upper().strip()
    stat_f = (request.args.get("status") or "").upper().strip()
    where = []
    params: list = []
    if role_f in ("ADMIN", "FACULTY", "STUDENT"):
        where.append("role=?")
        params.append(role_f)
    if stat_f in ("ACTIVE", "PENDING", "REJECTED"):
        where.append("account_status=?")
        params.append(stat_f)
    sql = "SELECT id, name, email, role, roll_no, mobile, department, year, section, semester, account_status, created_at FROM users"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY CASE role WHEN 'ADMIN' THEN 0 WHEN 'FACULTY' THEN 1 ELSE 2 END, created_at DESC"
    rows = db.execute(sql, params).fetchall()
    _audit(
        db,
        "USERS_EXPORTED",
        "INFO",
        user=adm,
        details=f"Exported {len(rows)} user(s) to CSV",
    )
    db.commit()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID",
            "Name",
            "Role",
            "Status",
            "Department",
            "Year",
            "Section",
            "Semester",
            "Email",
            "Mobile",
            "Joined",
        ]
    )
    for r in rows:
        uid_label = (
            "ADMIN"
            if r["role"] == "ADMIN"
            else (
                r["roll_no"]
                or actor_label_for_user(r["id"], r["role"], r["department"])
            )
        )
        writer.writerow(
            [
                _csv_safe(uid_label),
                _csv_safe(r["name"]),
                _csv_safe(r["role"]),
                _csv_safe(r["account_status"]),
                _csv_safe(r["department"]),
                _csv_safe(r["year"] or ""),
                _csv_safe(r["section"] or ""),
                _csv_safe(r["semester"]),
                _csv_safe(r["email"]),
                _csv_safe(r["mobile"]),
                _csv_safe(r["created_at"]),
            ]
        )
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="avitcse-all-users.csv"'},
    )


@api_bp.get("/admin/users/<user_id>/details")
@api_admin_required
def admin_user_details(user_id: str):
    db = get_db()
    u = db.execute(
        "SELECT id, name, email, role, roll_no, mobile, department, semester, year, section, account_status, created_at FROM users WHERE id=?",
        (user_id,),
    ).fetchone()
    if not u:
        return jsonify({"error": "User not found."}), 404
    profile = dict(u)
    profile["display_id"] = actor_label_for_user(
        u["id"], u["role"], u["department"], u["roll_no"], u["name"]
    )

    # Solved problems (distinct ACCEPTED)
    solved_rows = db.execute(
        """SELECT p.id AS problem_id, p.title, p.difficulty, p.problem_type, s.language,
                  MIN(CASE WHEN s.time_taken_sec > 0 THEN s.time_taken_sec ELSE 999999 END) AS best_time_sec,
                  MAX(s.created_at) AS last_submitted_at
           FROM submissions s JOIN problems p ON p.id=s.problem_id
           WHERE s.user_id=? AND s.status='ACCEPTED'
           GROUP BY p.id, p.title, p.difficulty, p.problem_type, s.language
           ORDER BY last_submitted_at DESC""",
        (user_id,),
    ).fetchall()
    solved_problems = []
    for r in solved_rows:
        d = dict(r)
        if d["best_time_sec"] >= 999999:
            d["best_time_sec"] = 0
        solved_problems.append(d)

    from ..ranking import ranked

    titles = {r["problem_id"]: r["title"] for r in solved_problems}
    leaderboard_ranks = [
        {
            "problem_id": r["problem_id"],
            "title": titles.get(r["problem_id"], ""),
            "rank": r["position"],
            "total_solvers": r["solvers"],
            "language": r["language"],
            "time_taken_sec": r["time_taken_sec"] or 0,
        }
        for r in ranked(db, user_id)
    ]

    # Exam attempts
    exam_attempts = [
        dict(r)
        for r in db.execute(
            """SELECT a.id, e.title AS exam_title, a.status, a.total_score, a.max_score,
                      a.violation_count, a.started_at, a.submitted_at
               FROM attempts a JOIN exams e ON e.id=a.exam_id
               WHERE a.user_id=? ORDER BY a.started_at DESC""",
            (user_id,),
        ).fetchall()
    ]

    # Activities & actions from audit_logs
    activities = [
        dict(r)
        for r in db.execute(
            """SELECT event_type, status, details, ip_address, user_agent, created_at
               FROM audit_logs WHERE user_id=? ORDER BY created_at DESC LIMIT 100""",
            (user_id,),
        ).fetchall()
    ]

    total_subs = db.execute(
        "SELECT COUNT(*) FROM submissions WHERE user_id=?", (user_id,)
    ).fetchone()[0]
    total_viols = sum(int(a["violation_count"] or 0) for a in exam_attempts)
    stats = {
        "problems_solved": len(titles),
        "total_submissions": total_subs,
        "exams_attempted": len(exam_attempts),
        "total_violations": total_viols,
        "top10_ranks": sum(1 for lr in leaderboard_ranks if lr["rank"] <= 10),
    }
    return jsonify(
        {
            "profile": profile,
            "stats": stats,
            "solved_problems": solved_problems,
            "leaderboard_ranks": leaderboard_ranks,
            "exam_attempts": exam_attempts,
            "activities": activities,
        }
    )


@api_bp.post("/admin/users/<user_id>/status")
@api_admin_required
def admin_update_user_status(user_id: str):
    db = get_db()
    adm = current_user()
    new_status = (
        str((request.get_json(silent=True) or {}).get("status") or "").upper().strip()
    )
    if new_status not in ("ACTIVE", "PENDING", "REJECTED"):
        return jsonify({"error": "Invalid status."}), 400
    target = db.execute(
        "SELECT id, role, department FROM users WHERE id=?", (user_id,)
    ).fetchone()
    if not target:
        return jsonify({"error": "User not found."}), 404
    if target["role"] == "ADMIN":
        return jsonify({"error": "Cannot modify master administrator status."}), 400
    db.execute(
        "UPDATE users SET session_version=session_version+1, account_status=? WHERE id=?",
        (new_status, user_id),
    )
    tlabel = actor_label_for_user(target["id"], target["role"], target["department"])
    _audit(
        db,
        "ADMIN_USER_STATUS",
        "INFO",
        user=adm,
        details=f"Set {tlabel} ({target['role']}) status -> {new_status}",
    )
    db.commit()
    return jsonify({"ok": True, "status": new_status})


# ---- ADMIN-ONLY AUDIT & LOGIN ACTIVITY LOGS (SORT, FILTER & CSV EXPORT) ----
def _query_audit_logs(
    db,
    role_filter: str,
    event_filter: str,
    status_filter: str,
    q: str,
    sort_key: str,
    limit: int = 500,
    with_total: bool = False,
):
    where: list[str] = []
    params: list = []
    if role_filter and role_filter != "ALL":
        where.append("role = ?")
        params.append(role_filter)
    if event_filter and event_filter != "ALL":
        where.append("event_type = ?")
        params.append(event_filter)
    if status_filter and status_filter != "ALL":
        where.append("status = ?")
        params.append(status_filter)
    if q:
        like = f"%{q}%"
        where.append(
            "(actor_label LIKE ? OR details LIKE ? OR ip_address LIKE ? OR event_type LIKE ? OR department LIKE ?)"
        )
        params.extend([like, like, like, like, like])

    order_map = {
        "newest": "created_at DESC",
        "oldest": "created_at ASC",
        "role": "role ASC, created_at DESC",
        "action": "event_type ASC, created_at DESC",
        "actor": "actor_label ASC, created_at DESC",
        "status": "status ASC, created_at DESC",
    }
    order_sql = order_map.get(sort_key, "created_at DESC")

    sql = "SELECT id, role, actor_label, department, event_type, status, details, ip_address, user_agent, created_at FROM audit_logs"
    if where:
        sql += " WHERE " + " AND ".join(where)
    if with_total:
        total = db.execute("SELECT COUNT(*) FROM audit_logs" + (" WHERE " + " AND ".join(where) if where else ""), params).fetchone()[0]
    sql += f" ORDER BY {order_sql} LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in db.execute(sql, params).fetchall()]
    return (rows, total) if with_total else rows


@api_bp.get("/admin/pending-summary")
@api_admin_required
def admin_pending_summary():
    db = get_db()
    pf = db.execute(
        "SELECT COUNT(*) FROM users WHERE role='FACULTY' AND account_status='PENDING'"
    ).fetchone()[0]
    ps = db.execute(
        "SELECT COUNT(*) FROM users WHERE role='STUDENT' AND account_status='PENDING'"
    ).fetchone()[0]
    return jsonify(
        {"pending_faculty": pf, "pending_students": ps, "total_pending": pf + ps}
    )


@api_bp.get("/admin/audit-logs")
@api_admin_required
def admin_get_audit_logs():
    db = get_db()
    role_f = (request.args.get("role") or "ALL").upper().strip()
    event_f = (request.args.get("event_type") or "ALL").upper().strip()
    status_f = (request.args.get("status") or "ALL").upper().strip()
    q = (request.args.get("q") or "").strip()
    sort_key = (request.args.get("sort") or "newest").lower().strip()
    if not (request.args.get("limit") or "300").isdecimal():
        return jsonify({"error": "Limit must be numeric."}), 422
    limit = max(10, min(1000, int(request.args.get("limit") or 300)))
    rows, total = _query_audit_logs(db, role_f, event_f, status_f, q, sort_key, limit, with_total=True)
    event_types = [
        r[0]
        for r in db.execute(
            "SELECT DISTINCT event_type FROM audit_logs ORDER BY event_type ASC"
        ).fetchall()
    ]
    since_24h = (
        (datetime.now(timezone.utc) - timedelta(hours=24))
        .isoformat()
        .replace("+00:00", "Z")
    )
    fac_24h = db.execute(
        "SELECT COUNT(*) FROM audit_logs WHERE role='FACULTY' AND event_type='LOGIN_SUCCESS' AND created_at>=?",
        (since_24h,),
    ).fetchone()[0]
    stu_24h = db.execute(
        "SELECT COUNT(*) FROM audit_logs WHERE role='STUDENT' AND event_type='LOGIN_SUCCESS' AND created_at>=?",
        (since_24h,),
    ).fetchone()[0]
    adm_24h = db.execute(
        "SELECT COUNT(*) FROM audit_logs WHERE role='ADMIN' AND event_type='LOGIN_SUCCESS' AND created_at>=?",
        (since_24h,),
    ).fetchone()[0]
    failed_24h = db.execute(
        "SELECT COUNT(*) FROM audit_logs WHERE event_type='LOGIN_FAILED' AND status='FAILED' AND created_at>=?",
        (since_24h,),
    ).fetchone()[0]
    return jsonify(
        {
            "logs": rows,
            "event_types": event_types,
            "faculty_logins_24h": fac_24h,
            "student_logins_24h": stu_24h,
            "admin_logins_24h": adm_24h,
            "failed_logins_24h": failed_24h,
            "total_matching": total,
        }
    )


@api_bp.get("/admin/audit-logs/export-csv")
@api_admin_required
def admin_export_audit_csv():
    db = get_db()
    adm = current_user()
    role_f = (request.args.get("role") or "ALL").upper().strip()
    event_f = (request.args.get("event_type") or "ALL").upper().strip()
    status_f = (request.args.get("status") or "ALL").upper().strip()
    q = (request.args.get("q") or "").strip()
    sort_key = (request.args.get("sort") or "newest").lower().strip()
    rows = _query_audit_logs(db, role_f, event_f, status_f, q, sort_key, limit=5000)

    _audit(
        db,
        "AUDIT_EXPORTED",
        "INFO",
        user=adm,
        details=f"Exported {len(rows)} audit log row(s) to CSV (role={role_f}, action={event_f}, sort={sort_key})",
    )
    db.commit()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Timestamp (UTC)",
            "Actor ID",
            "Role",
            "Department",
            "Event / Action",
            "Status",
            "Details",
            "IP Address",
            "Browser / Device",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                _csv_safe(r["created_at"]),
                _csv_safe(r["actor_label"]),
                _csv_safe(r["role"]),
                _csv_safe(r["department"]),
                _csv_safe(r["event_type"]),
                _csv_safe(r["status"]),
                _csv_safe(r["details"]),
                _csv_safe(r["ip_address"]),
                _csv_safe(r["user_agent"]),
            ]
        )
    fname = f"campusrank-audit-logs-{role_f.lower()}.csv"
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@api_bp.post("/faculty/retests/<req_id>/approve")
@api_faculty_required
def approve_retest(req_id: str):
    db = get_db()
    fac = current_user()
    rr = db.execute("SELECT * FROM retest_requests WHERE id=?", (req_id,)).fetchone()
    if not rr or rr["status"] != "PENDING":
        return jsonify({"error": "Pending retest request not found."}), 404
    note = str(
        (request.get_json(silent=True) or {}).get("faculty_note")
        or "Approved for retest."
    )
    att = db.execute(
        "SELECT * FROM attempts WHERE archived=0 AND exam_id=? AND user_id=?",
        (rr["exam_id"], rr["user_id"]),
    ).fetchone()
    if not att or att["id"] != rr["attempt_id"]:
        return jsonify({"error": "This review is out of date."}), 409
    if not db.execute(
        "UPDATE retest_requests SET status='APPROVED', faculty_note=?, reviewed_by=?, reviewed_at=? WHERE id=? AND status='PENDING'",
        (note, fac["id"], now_iso(), req_id),
    ).rowcount:
        db.rollback()
        return jsonify({"error": "This review is out of date."}), 409
    if att:
        _archive_attempt(db, dict(att), fac["id"], rr["reason"])
    _audit(
        db,
        "RETEST_APPROVED",
        "SUCCESS",
        user=fac,
        details=f"Approved retest for {anon_label(rr['user_id'])}",
    )
    db.commit()
    return jsonify({"ok": True})


@api_bp.post("/faculty/retests/<req_id>/reject")
@api_faculty_required
def reject_retest(req_id: str):
    db = get_db()
    fac = current_user()
    rr = db.execute("SELECT * FROM retest_requests WHERE id=?", (req_id,)).fetchone()
    if not rr or rr["status"] != "PENDING":
        return jsonify({"error": "Pending retest request not found."}), 404
    note = str(
        (request.get_json(silent=True) or {}).get("faculty_note")
        or "Declined after reviewing logs."
    )
    if not db.execute(
        "UPDATE retest_requests SET status='REJECTED', faculty_note=?, reviewed_by=?, reviewed_at=? WHERE id=? AND status='PENDING'",
        (note, fac["id"], now_iso(), req_id),
    ).rowcount:
        db.rollback()
        return jsonify({"error": "This review is out of date."}), 409
    _audit(
        db,
        "RETEST_REJECTED",
        "INFO",
        user=fac,
        details=f"Rejected retest for {anon_label(rr['user_id'])}",
    )
    db.commit()
    return jsonify({"ok": True})


@api_bp.post("/faculty/exams/<exam_id>/attempts/<attempt_id>/retest")
@api_faculty_required
def grant_direct_retest(exam_id: str, attempt_id: str):
    db = get_db()
    fac = current_user()
    att = db.execute(
        "SELECT * FROM attempts WHERE id=? AND exam_id=?", (attempt_id, exam_id)
    ).fetchone()
    if not att:
        return jsonify({"error": "Attempt not found."}), 404
    reason = str(
        (request.get_json(silent=True) or {}).get("reason")
        or "Retest granted by faculty."
    )
    num = _archive_attempt(db, dict(att), fac["id"], reason)
    _audit(
        db,
        "RETEST_GRANTED",
        "SUCCESS",
        user=fac,
        details=f"Direct retest for {anon_label(att['user_id'])} (arch #{num})",
    )
    db.commit()
    return jsonify({"ok": True, "archived_attempt_number": num})


@api_bp.post("/faculty/exams/<exam_id>/grant-retest-bulk")
@api_faculty_required
def bulk_retest(exam_id: str):
    db = get_db()
    fac = current_user()
    rows = db.execute(
        "SELECT * FROM attempts WHERE archived=0 AND exam_id=? AND status IN ('CANCELLED_VIOLATION','AUTO_SUBMITTED_VIOLATION','FORCE_TERMINATED')",
        (exam_id,),
    ).fetchall()
    for r in rows:
        _archive_attempt(db, dict(r), fac["id"], "Bulk retest granted by faculty.")
    _audit(
        db,
        "BULK_RETEST",
        "SUCCESS",
        user=fac,
        details=f"Granted bulk retest to {len(rows)} candidate(s)",
    )
    db.commit()
    return jsonify({"ok": True, "granted": len(rows)})


@api_bp.post("/faculty/exams/<exam_id>/attempts/<attempt_id>/terminate")
@api_faculty_required
def force_terminate(exam_id: str, attempt_id: str):
    db = get_db()
    fac = current_user()
    if not db.execute(
        "SELECT id FROM attempts WHERE id=? AND exam_id=? AND archived=0",
        (attempt_id, exam_id),
    ).fetchone():
        return jsonify({"error": "Attempt not found."}), 404
    fin = _finalize_attempt(
        db,
        attempt_id,
        "FORCE_TERMINATED",
        "Stopped by faculty invigilator.",
        "FORCE_TERMINATED",
        "CRITICAL",
        require_transition=True,
    )
    if not fin:
        return jsonify({"error": "Attempt already closed. Refresh the monitor."}), 409
    if fin:
        _audit(
            db,
            "FORCE_TERMINATED",
            "INFO",
            user=fac,
            details=f"Terminated attempt for {anon_label(fin['user_id'])}",
        )
        db.commit()
    return jsonify({"attempt": fin})


@api_bp.get("/faculty/exams/<exam_id>/plagiarism")
@api_faculty_required
def plagiarism(exam_id: str):
    db = get_db()
    subs = [
        dict(r)
        for r in db.execute(
            """SELECT s.user_id, u.department, s.problem_id, p.title AS problem_title, s.language, s.code, s.score
               FROM submissions s JOIN users u ON u.id=s.user_id JOIN problems p ON p.id=s.problem_id
               WHERE s.exam_id=? AND s.attempt_id IN (SELECT id FROM attempts WHERE archived=0) ORDER BY s.created_at DESC""",
            (exam_id,),
        ).fetchall()
    ]
    return jsonify({"pairs": compute_similarity_pairs(subs, 0.65)})


@api_bp.get("/faculty/exams/<exam_id>/export-csv")
@api_faculty_required
def export_csv(exam_id: str):
    db = get_db()
    rows = db.execute(
        """SELECT a.*, u.department, u.semester FROM attempts a JOIN users u ON u.id=a.user_id
           WHERE a.archived=0 AND a.exam_id=? ORDER BY a.total_score DESC""",
        (exam_id,),
    ).fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Candidate ID",
            "Department",
            "Semester",
            "Status",
            "Violations",
            "Score",
            "Max Score",
            "Started At",
            "Submitted At",
        ]
    )
    for a in rows:
        writer.writerow(
            [
                _csv_safe(anon_label(a["user_id"])),
                _csv_safe(a["department"]),
                _csv_safe(a["semester"]),
                _csv_safe(a["status"]),
                a["violation_count"],
                "" if a["status"] in ("IN_PROGRESS", "GRADING") else a["total_score"],
                a["max_score"],
                _csv_safe(a["started_at"]),
                _csv_safe(a["submitted_at"] or ""),
            ]
        )
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="exam-results-anonymized.csv"'
        },
    )


@api_bp.get("/faculty/users")
@api_faculty_required
def faculty_users_privacy():
    """Privacy-protected endpoint: omits personal name, email, mobile, and reg_no."""
    rows = (
        get_db()
        .execute(
            "SELECT id, role, department, semester, created_at FROM users ORDER BY role, department"
        )
        .fetchall()
    )
    return jsonify(
        {
            "privacy_protected": True,
            "users": [
                {
                    "display_id": anon_label(r["id"]),
                    "role": r["role"],
                    "department": r["department"],
                    "semester": r["semester"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ],
        }
    )


# ==================== UPLOAD QUESTION PAPER -> PRACTICE ARENA ====================
@api_bp.get("/faculty/paper/template")
@api_faculty_required
def download_paper_template():
    sample = """Q1. Reverse Words in a Sentence [Easy] (20 marks)
Given a line of text, reverse the order of words separated by spaces.
Input Format: A single line string S.
Output Format: Words printed in reverse order separated by a single space.
Sample Input:
hello college world
Sample Output:
world college hello

Q2. Maximum Product Subarray [Medium] (30 marks)
Given an integer array of length N, find the contiguous non-empty subarray with the largest product.
Input Format: First line N, second line N space-separated integers.
Output Format: Single integer maximum product.
Sample Input:
4
2 3 -2 4
Sample Output:
6

Q3. SQL: Active CSE Employees [Easy] (20 marks)
Write a SQL query to select name and salary of employees in dept 'CSE' earning above 50000.
CREATE TABLE Employees (id INT, name TEXT, dept TEXT, salary INT);
INSERT INTO Employees VALUES (1, 'Asha', 'CSE', 65000);
INSERT INTO Employees VALUES (2, 'Raju', 'IT', 70000);
INSERT INTO Employees VALUES (3, 'Neha', 'CSE', 45000);
Expected Output:
name | salary
Asha | 65000
"""
    return Response(
        sample,
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="sample-question-paper.txt"'
        },
    )


@api_bp.post("/faculty/paper/parse")
@api_faculty_required
def parse_question_paper():
    uploaded = request._r().state.paper
    if uploaded:
        name, raw = uploaded
        if name.lower().rsplit(".", 1)[-1] not in {
            "txt",
            "md",
            "csv",
            "json",
            "docx",
            "pdf",
        }:
            return jsonify({"error": "Unsupported paper format."}), 400
        if not raw:
            return jsonify({"error": "Uploaded file is empty."}), 400
        try:
            parsed = parse_uploaded_paper(name, raw)
            return jsonify(parsed)
        except Exception as exc:
            return (
                jsonify(
                    {
                        "error": "Could not parse this document. Check its format and size."
                    }
                ),
                400,
            )

    body = request.get_json(silent=True) or {}
    text = str(body.get("text") or "").strip()
    if not text:
        return (
            jsonify(
                {
                    "error": "Please upload a file (.docx, .txt, .md, .csv, .json, .pdf) or paste question paper text."
                }
            ),
            400,
        )
    questions = parse_plain_text_paper(text)
    warnings = (
        []
        if questions
        else [
            "No numbered questions detected. Label them like 'Q1.', 'Q2.', 'Question 1:'."
        ]
    )
    return jsonify(
        {
            "filename": "pasted-text.txt",
            "char_count": len(text),
            "questions": questions,
            "warnings": warnings,
        }
    )


@api_bp.post("/faculty/paper/import")
@api_faculty_required
def import_question_paper():
    db = get_db()
    u = current_user()
    d = request.get_json(silent=True) or {}
    items = d.get("questions") or []
    if not isinstance(items, list) or not items:
        return jsonify({"error": "No questions selected to import."}), 400

    if len(items) > 100 or not all(
        isinstance(item, dict)
        and str(item.get("title") or "").strip()
        and _valid_cases(item.get("test_cases"))
        for item in items
    ):
        return (
            jsonify(
                {
                    "error": "Provide 1–100 titled problems, each with 1–50 tests and expected outputs."
                }
            ),
            422,
        )
    imported = []
    ts = now_iso()
    for item in items:
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        ptype = "SQL" if str(item.get("problem_type") or "").upper() == "SQL" else "DSA"
        diff = (
            item.get("difficulty")
            if item.get("difficulty") in ("Easy", "Medium", "Hard")
            else "Medium"
        )
        topic = str(item.get("topic") or "Algorithms").strip()
        sql_schema = str(item.get("sql_schema") or "")
        starter = auto_generate_starter(ptype, title, topic, sql_schema)
        pid = new_id("prob")
        slug = f"{_slugify(title)}-{pid[-5:]}"
        pts = max(1, min(200, int(item.get("points") or 20)))

        db.execute(
            """INSERT INTO problems (id, title, slug, problem_type, difficulty, topic, points, time_limit_ms,
               description, input_format, output_format, constraints, sql_schema, starter_code_json,
               is_practice_visible, created_by, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 4000, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                pid,
                title[:140],
                slug,
                ptype,
                diff,
                topic[:60],
                pts,
                str(item.get("description") or title),
                str(item.get("input_format") or ""),
                str(item.get("output_format") or ""),
                str(item.get("constraints") or ""),
                sql_schema,
                json.dumps(starter),
                int(d.get("is_practice_visible") is True),
                u["id"],
                ts,
                ts,
            ),
        )
        tcs = item.get("test_cases") or []
        for idx, tc in enumerate(tcs):
            exp = str(tc.get("expected_output") or "")
            inp = str(tc.get("input") or "")
            if not exp and not inp:
                continue
            db.execute(
                """INSERT INTO test_cases (id, problem_id, input, expected_output, is_sample, explanation, weight, sort_order)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    new_id("tc"),
                    pid,
                    inp,
                    exp,
                    1 if tc.get("is_sample", True) else 0,
                    str(tc.get("explanation") or ""),
                    max(1, int(tc.get("weight") or 1)),
                    idx,
                ),
            )
        imported.append(
            {
                "id": pid,
                "title": title,
                "problem_type": ptype,
                "difficulty": diff,
                "points": pts,
            }
        )

    _audit(
        db,
        "PAPER_IMPORTED",
        "SUCCESS",
        user=u,
        details=f"Published {len(imported)} question(s) to Problems",
    )
    db.commit()
    return (
        jsonify({"ok": True, "imported_count": len(imported), "problems": imported}),
        201,
    )
