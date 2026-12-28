"""Server-side rendered Jinja2 view routes for CampusRank Py."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from ..compat import Blueprint, redirect, render_template, session, url_for

from ..auth import (
    admin_required,
    current_user,
    faculty_required,
    is_mobile_request,
    login_required,
)
from ..db import actor_label_for_user, anon_label, get_db, log_audit, now_iso
from ..judge import get_available_languages, get_sql_schema_tables

views_bp = Blueprint("views", __name__)


def exam_matches_user(exam: dict, user: dict) -> bool:
    """Return True if student belongs to the exam's targeted Department & Semester."""
    if user.get("role") in ("FACULTY", "ADMIN"):
        return True
    t_dept = str(exam.get("target_dept") or "ALL").upper().strip()
    t_sem = str(exam.get("target_semester") or "ALL").upper().strip()
    if t_dept != "ALL":
        allowed_depts = {d.strip() for d in t_dept.split(",") if d.strip()}
        if str(user.get("department") or "").upper() not in allowed_depts:
            return False
    if t_sem != "ALL":
        allowed_sems = {s.strip() for s in t_sem.split(",") if s.strip()}
        if str(user.get("semester") or "").upper() not in allowed_sems:
            return False
    return True


def schedule_state(exam: dict) -> str:
    if exam["status"] == "DRAFT":
        return "DRAFT"
    if exam["status"] == "CLOSED":
        return "ENDED"
    now = datetime.now(timezone.utc)
    if exam.get("start_at"):
        try:
            st = datetime.fromisoformat(exam["start_at"].replace("Z", "+00:00"))
            if now < st:
                return "UPCOMING"
        except Exception:
            pass
    if exam.get("end_at"):
        try:
            et = datetime.fromisoformat(exam["end_at"].replace("Z", "+00:00"))
            if now >= et:
                return "ENDED"
        except Exception:
            pass
    return "LIVE"


def _home_redirect(u: dict):
    if u["role"] == "ADMIN":
        return redirect(url_for("views.admin_portal"))
    if u["role"] == "FACULTY":
        return redirect(url_for("views.faculty_overview"))
    return redirect(url_for("views.dashboard"))


@views_bp.route("/")
def index():
    u = current_user()
    if not u:
        return redirect(url_for("views.auth_page"))
    return _home_redirect(u)


@views_bp.route("/auth")
def auth_page():
    u = current_user()
    if u:
        return _home_redirect(u)
    return render_template("auth.html")


@views_bp.route("/admin/login")
def admin_login_page():
    u = current_user()
    if u and u["role"] == "ADMIN":
        return redirect(url_for("views.admin_portal"))
    return render_template("admin_login.html")


@views_bp.route("/logout")
def logout_page():
    return redirect(url_for("views.auth_page"))


def _compute_practice_stats(db, user_id: str) -> tuple[list[dict], dict]:
    rows = db.execute(
        "SELECT id, title, problem_type, difficulty, topic, points FROM problems WHERE is_practice_visible=1 ORDER BY CASE difficulty WHEN 'Easy' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, problem_type, title"
    ).fetchall()
    sub_stats = {
        r["problem_id"]: dict(r)
        for r in db.execute(
            "SELECT problem_id, MAX(score) AS best_score, MAX(CASE WHEN status='ACCEPTED' THEN 1 ELSE 0 END) AS solved, COUNT(*) AS tries FROM submissions WHERE user_id=? AND attempt_id IS NULL GROUP BY problem_id",
            (user_id,),
        ).fetchall()
    }
    # Compute consecutive-day accepted submission streak
    day_rows = db.execute(
        "SELECT DISTINCT substr(created_at, 1, 10) AS d FROM submissions WHERE user_id=? AND attempt_id IS NULL AND status='ACCEPTED' ORDER BY d DESC",
        (user_id,),
    ).fetchall()
    days = {r["d"] for r in day_rows if r["d"]}
    streak = 0
    cursor = datetime.now(timezone.utc).date()
    from datetime import timedelta

    if (
        cursor.isoformat() not in days
        and (cursor - timedelta(days=1)).isoformat() in days
    ):
        cursor = cursor - timedelta(days=1)
    while cursor.isoformat() in days:
        streak += 1
        cursor = cursor - timedelta(days=1)

    problems = []
    easy_t = easy_s = med_t = med_s = hard_t = hard_s = 0
    xp = 0
    topic_counts: dict[str, dict] = {}
    unsolved_ids: list[str] = []

    # Compute per-problem user rank based on fastest ACCEPTED solve time
    rank_map: dict[str, tuple[int, int]] = {}
    from ..ranking import ranked

    for ar in ranked(db, user_id):
        rank_map[ar["problem_id"]] = (ar["position"], ar["time_taken_sec"] or 0)

    for r in rows:
        d = dict(r)
        st = sub_stats.get(d["id"], {})
        d["solved"] = bool(st.get("solved"))
        d["best_score"] = round(float(st.get("best_score") or 0), 1)
        d["tries"] = int(st.get("tries") or 0)
        rk = rank_map.get(d["id"])
        d["my_rank"] = rk[0] if rk else None
        d["my_time_sec"] = rk[1] if rk else 0
        xp += d["best_score"]
        if d["difficulty"] == "Easy":
            easy_t += 1
            if d["solved"]:
                easy_s += 1
        elif d["difficulty"] == "Hard":
            hard_t += 1
            if d["solved"]:
                hard_s += 1
        else:
            med_t += 1
            if d["solved"]:
                med_s += 1
        tc = topic_counts.setdefault(
            d["topic"], {"topic": d["topic"], "total": 0, "solved": 0}
        )
        tc["total"] += 1
        if d["solved"]:
            tc["solved"] += 1
        else:
            unsolved_ids.append(d["id"])
        problems.append(d)

    total = len(problems)
    solved = easy_s + med_s + hard_s
    import random

    summary = {
        "total": total,
        "solved": solved,
        "pct": int(round((solved / total) * 100)) if total else 0,
        "easy_total": easy_t,
        "easy_solved": easy_s,
        "med_total": med_t,
        "med_solved": med_s,
        "hard_total": hard_t,
        "hard_solved": hard_s,
        "xp": int(round(xp)),
        "streak": streak,
        "dsa_count": sum(1 for p in problems if p["problem_type"] == "DSA"),
        "sql_count": sum(1 for p in problems if p["problem_type"] == "SQL"),
        "topics": sorted(
            topic_counts.values(), key=lambda x: (-x["total"], x["topic"])
        ),
        "random_unsolved_id": (
            random.choice(unsolved_ids)
            if unsolved_ids
            else (problems[0]["id"] if problems else None)
        ),
    }
    return problems, summary


@views_bp.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    u = current_user()
    rows = db.execute(
        "SELECT * FROM exams WHERE status IN ('PUBLISHED','CLOSED') ORDER BY COALESCE(start_at, created_at) DESC"
    ).fetchall()
    exams = []
    aggregates = {
        r["exam_id"]: dict(r)
        for r in db.execute(
            "SELECT ep.exam_id,COUNT(*) n,SUM(COALESCE(ep.points_override,p.points)) points FROM exam_problems ep JOIN problems p ON p.id=ep.problem_id GROUP BY ep.exam_id"
        ).fetchall()
    }
    mine = {
        r["exam_id"]: dict(r)
        for r in db.execute(
            "SELECT * FROM attempts WHERE archived=0 AND user_id=?", (u["id"],)
        ).fetchall()
    }
    reviews = {
        r["exam_id"]: dict(r)
        for r in db.execute(
            "SELECT * FROM retest_requests WHERE user_id=? ORDER BY created_at",
            (u["id"],),
        ).fetchall()
    }
    for r in rows:
        e = dict(r)
        if not exam_matches_user(e, u):
            continue
        e["schedule_state"] = schedule_state(e)
        e["allowed_languages"] = json.loads(
            e["allowed_languages_json"] or '["python","java","sql"]'
        )
        totals = aggregates.get(e["id"], {})
        e["problem_count"] = totals.get("n", 0)
        e["total_points"] = totals.get("points", 0)
        e["attempt"] = mine.get(e["id"])
        e["retest_request"] = reviews.get(e["id"])
        exams.append(e)
    _, prac_stats = _compute_practice_stats(db, u["id"])
    return render_template("dashboard.html", server_time=now_iso(), exams=exams, prac_stats=prac_stats)


@views_bp.route("/exam/<exam_id>/gate")
@login_required
def exam_gate(exam_id: str):
    db = get_db()
    u = current_user()
    row = db.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
    if not row or (row["status"] == "DRAFT" and u["role"] != "FACULTY"):
        return render_template("error.html", code=404, message="Exam not found."), 404
    e = dict(row)
    if not exam_matches_user(e, u):
        return (
            render_template(
                "error.html",
                code=403,
                message="This exam is not assigned to your department/semester.",
            ),
            403,
        )
    e["schedule_state"] = schedule_state(e)
    e["allowed_languages"] = json.loads(
        e["allowed_languages_json"] or '["python","java","sql"]'
    )
    e["problem_count"] = db.execute(
        "SELECT COUNT(*) FROM exam_problems WHERE exam_id=?", (e["id"],)
    ).fetchone()[0]
    e["total_points"] = db.execute(
        "SELECT COALESCE(SUM(COALESCE(ep.points_override, p.points)),0) FROM exam_problems ep JOIN problems p ON p.id=ep.problem_id WHERE ep.exam_id=?",
        (e["id"],),
    ).fetchone()[0]
    att = db.execute(
        "SELECT * FROM attempts WHERE archived=0 AND exam_id=? AND user_id=?",
        (e["id"], u["id"]),
    ).fetchone()
    if att and att["status"] != "IN_PROGRESS":
        return redirect(url_for("views.attempt_view", attempt_id=att["id"]))
    return render_template(
        "exam_gate.html",
        exam=e,
        attempt=dict(att) if att else None,
        is_mobile=is_mobile_request(),
    )


@views_bp.route("/attempt/<attempt_id>")
@login_required
def attempt_view(attempt_id: str):
    db = get_db()
    u = current_user()
    att_row = db.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not att_row:
        return (
            render_template("error.html", code=404, message="Attempt not found."),
            404,
        )
    if att_row["user_id"] != u["id"] and u["role"] not in ("FACULTY", "ADMIN"):
        return render_template("error.html", code=403, message="Access denied."), 403
    att = dict(att_row)
    if att["status"] == "IN_PROGRESS" and att["user_id"] == u["id"]:
        try:
            exp = datetime.fromisoformat(str(att["expires_at"]).replace("Z", "+00:00"))
            if datetime.now(timezone.utc) >= exp:
                from .api import _finalize_attempt

                att = (
                    _finalize_attempt(
                        db,
                        att["id"],
                        "AUTO_SUBMITTED_TIME",
                        "Time limit expired.",
                        "TIME_EXPIRED",
                        "WARN",
                    )
                    or att
                )
        except Exception:
            pass
    exam = dict(
        db.execute("SELECT * FROM exams WHERE id=?", (att["exam_id"],)).fetchone()
    )
    exam["allowed_languages"] = json.loads(
        exam["allowed_languages_json"] or '["python","java","sql"]'
    )

    prob_rows = db.execute(
        """SELECT p.*, ep.points_override FROM exam_problems ep
           JOIN problems p ON p.id=ep.problem_id WHERE ep.exam_id=? ORDER BY ep.sort_order ASC""",
        (exam["id"],),
    ).fetchall()
    problems = []
    for p in prob_rows:
        pd = dict(p)
        pd["points"] = (
            pd["points_override"] if pd["points_override"] is not None else pd["points"]
        )
        pd["starter_code"] = json.loads(pd["starter_code_json"] or "{}")
        pd["sql_tables"] = (
            get_sql_schema_tables(pd.get("sql_schema", ""))
            if pd["problem_type"] == "SQL"
            else []
        )
        pd["sample_tests"] = [
            dict(tc)
            for tc in db.execute(
                "SELECT id, input, expected_output, explanation FROM test_cases WHERE problem_id=? AND is_sample=1 ORDER BY sort_order",
                (pd["id"],),
            ).fetchall()
        ]
        pd["total_tests"] = db.execute(
            "SELECT COUNT(*) FROM test_cases WHERE problem_id=?", (pd["id"],)
        ).fetchone()[0]
        problems.append(pd)

    if att["status"] == "GRADING":
        return render_template("grading.html", attempt=att)
    if att["status"] != "IN_PROGRESS":
        events = [
            dict(r)
            for r in db.execute(
                "SELECT event_type, severity, details, created_at FROM proctor_events WHERE attempt_id=? ORDER BY created_at ASC",
                (att["id"],),
            ).fetchall()
        ]
        prog = {
            r["problem_id"]: dict(r)
            for r in db.execute(
                "SELECT problem_id, MAX(score) AS best_score, MAX(passed_count) AS best_passed, MAX(total_count) AS total_count FROM submissions WHERE attempt_id=? GROUP BY problem_id",
                (att["id"],),
            ).fetchall()
        }
        rt = db.execute(
            "SELECT * FROM retest_requests WHERE exam_id=? AND user_id=? ORDER BY created_at DESC LIMIT 1",
            (exam["id"], att["user_id"]),
        ).fetchone()
        return render_template(
            "attempt_summary.html",
            evidence=[
                dict(x)
                for x in db.execute(
                    """SELECT p.title,s.language,s.code,s.created_at saved,s.status kind
               FROM submissions s JOIN problems p ON s.problem_id=p.id WHERE s.attempt_id=?
               UNION ALL SELECT p.title,d.language,d.code,d.updated_at,'Draft' FROM code_drafts d
               JOIN problems p ON d.problem_id=p.id WHERE d.attempt_id=? ORDER BY saved DESC""",
                    (attempt_id, attempt_id),
                ).fetchall()
            ],
            attempt=att,
            exam=exam,
            problems=problems,
            progress=prog,
            events=events,
            retest_request=dict(rt) if rt else None,
        )

    drafts_raw = db.execute(
        "SELECT problem_id, language, code FROM code_drafts WHERE attempt_id=?",
        (att["id"],),
    ).fetchall()
    drafts: dict[str, dict[str, str]] = {}
    for d in drafts_raw:
        drafts.setdefault(d["problem_id"], {})[d["language"]] = d["code"]

    langs = [l for l in get_available_languages() if l["available"]]
    return render_template(
        "exam_ide.html", server_time=now_iso(),
        attempt=att,
        exam=exam,
        problems=problems,
        drafts=drafts,
        languages=[{k: v for k, v in l.items() if k != "cmd"} for l in langs],
    )


@views_bp.route("/practice")
@login_required
def practice_list():
    db = get_db()
    u = current_user()
    problems, summary = _compute_practice_stats(db, u["id"])
    return render_template("practice.html", problems=problems, summary=summary)


@views_bp.route("/practice/<problem_id>")
@login_required
def practice_ide(problem_id: str):
    db = get_db()
    u = current_user()
    row = db.execute(
        "SELECT * FROM problems WHERE id=? AND is_practice_visible=1", (problem_id,)
    ).fetchone()
    if not row:
        return (
            render_template("error.html", code=404, message="Problem not found."),
            404,
        )
    p = dict(row)
    p["starter_code"] = json.loads(p["starter_code_json"] or "{}")
    p["sql_tables"] = (
        get_sql_schema_tables(p.get("sql_schema", ""))
        if p["problem_type"] == "SQL"
        else []
    )
    p["sample_tests"] = [
        dict(tc)
        for tc in db.execute(
            "SELECT id, input, expected_output, explanation FROM test_cases WHERE problem_id=? AND is_sample=1 ORDER BY sort_order",
            (p["id"],),
        ).fetchall()
    ]
    p["total_tests"] = db.execute(
        "SELECT COUNT(*) FROM test_cases WHERE problem_id=?", (p["id"],)
    ).fetchone()[0]
    subs = [
        dict(s)
        for s in db.execute(
            "SELECT id, language, code, status, passed_count, total_count, score, max_score, execution_ms, time_taken_sec, created_at FROM submissions WHERE attempt_id IS NULL AND problem_id=? AND user_id=? ORDER BY created_at DESC LIMIT 30",
            (p["id"], u["id"]),
        ).fetchall()
    ]
    langs = [
        {k: v for k, v in l.items() if k != "cmd"}
        for l in get_available_languages()
        if (
            l["id"] == "sql"
            if p["problem_type"] == "SQL"
            else l["id"] != "sql" and l["available"]
        )
    ]
    all_probs, _ = _compute_practice_stats(db, u["id"])
    next_id = next(
        (x["id"] for x in all_probs if x["id"] != p["id"] and not x["solved"]), None
    )
    if not next_id and len(all_probs) > 1:
        ids = [x["id"] for x in all_probs]
        idx = ids.index(p["id"]) if p["id"] in ids else 0
        next_id = ids[(idx + 1) % len(ids)]
    return render_template(
        "practice_ide.html",
        problem=p,
        submissions=subs,
        languages=langs,
        next_problem_id=next_id,
    )


@views_bp.route("/history")
@login_required
def history():
    db = get_db()
    u = current_user()
    if u["role"] in ("FACULTY", "ADMIN"):
        return _home_redirect(u)
    attempts = [
        dict(r)
        for r in db.execute(
            """SELECT a.*, e.title AS exam_title
               FROM attempts a JOIN exams e ON e.id=a.exam_id
               WHERE a.archived=0 AND a.user_id=? ORDER BY a.started_at DESC""",
            (u["id"],),
        ).fetchall()
    ]
    for a in attempts:
        rt = db.execute(
            "SELECT status, faculty_note FROM retest_requests WHERE exam_id=? AND user_id=? ORDER BY created_at DESC LIMIT 1",
            (a["exam_id"], u["id"]),
        ).fetchone()
        a["retest_status"] = rt["status"] if rt else None
    archived = [
        dict(r)
        for r in db.execute(
            """SELECT h.*, e.title AS exam_title
               FROM attempt_history h JOIN exams e ON e.id=h.exam_id
               WHERE h.user_id=? ORDER BY h.archived_at DESC""",
            (u["id"],),
        ).fetchall()
    ]
    return render_template("history.html", attempts=attempts, archived=archived)


@views_bp.route("/faculty")
@faculty_required
def faculty_overview():
    db = get_db()
    pending_retests = db.execute(
        "SELECT COUNT(*) FROM retest_requests WHERE status='PENDING'"
    ).fetchone()[0]
    pending_students = [
        {
            "id": r["id"],
            "display_id": actor_label_for_user(
                r["id"], r["role"], r["department"], r["roll_no"]
            ),
            "department": r["department"],
            "semester": r["semester"],
            "created_at": r["created_at"],
        }
        for r in db.execute(
            "SELECT id, role, department, semester, roll_no, created_at FROM users WHERE role='STUDENT' AND account_status='PENDING' ORDER BY created_at DESC"
        ).fetchall()
    ]
    stats = {
        "active_attempts": db.execute(
            "SELECT COUNT(*) FROM attempts WHERE status='IN_PROGRESS'"
        ).fetchone()[0],
        "total_exams": db.execute("SELECT COUNT(*) FROM exams").fetchone()[0],
        "total_problems": db.execute("SELECT COUNT(*) FROM problems").fetchone()[0],
        "total_students": db.execute(
            "SELECT COUNT(*) FROM users WHERE role='STUDENT' AND account_status='ACTIVE'"
        ).fetchone()[0],
        "violations": db.execute(
            "SELECT COUNT(*) FROM proctor_events WHERE counts_as_violation=1"
        ).fetchone()[0],
        "pending_retests": pending_retests,
        "pending_students": len(pending_students),
    }
    exams = []
    for r in db.execute("SELECT * FROM exams ORDER BY created_at DESC").fetchall():
        e = dict(r)
        e["schedule_state"] = schedule_state(e)
        e["problem_count"] = db.execute(
            "SELECT COUNT(*) FROM exam_problems WHERE exam_id=?", (e["id"],)
        ).fetchone()[0]
        att_agg = db.execute(
            """SELECT COUNT(*) AS cnt, AVG(CASE WHEN status NOT IN ('IN_PROGRESS','GRADING') THEN total_score END) AS avg_s,
                      SUM(CASE WHEN status IN ('IN_PROGRESS','GRADING') THEN 1 ELSE 0 END) AS pending,
                      COALESCE(MAX(max_score), 0) AS max_s,
                      COALESCE(SUM(violation_count), 0) AS viols
               FROM attempts WHERE archived=0 AND exam_id=?""",
            (e["id"],),
        ).fetchone()
        e["attempt_count"] = att_agg["cnt"]
        e["pending"] = att_agg["pending"] or 0
        e["avg_score"] = round(float(att_agg["avg_s"]), 1) if att_agg["avg_s"] is not None else None
        e["max_score_val"] = round(float(att_agg["max_s"] or 0), 1)
        e["violations_sum"] = int(att_agg["viols"] or 0)
        e["allowed_languages"] = json.loads(
            e["allowed_languages_json"] or '["python","java","sql"]'
        )
        exams.append(e)
    problems = []
    for r in db.execute(
        "SELECT p.id, p.title, p.problem_type, p.difficulty, p.topic, p.points, p.is_practice_visible, COALESCE(c.sample_count,0) sample_count, COALESCE(c.hidden_count,0) hidden_count FROM problems p LEFT JOIN (SELECT problem_id, SUM(is_sample) sample_count, COUNT(*)-SUM(is_sample) hidden_count FROM test_cases GROUP BY problem_id) c ON c.problem_id=p.id ORDER BY p.problem_type, p.difficulty, p.title"
    ).fetchall():
        pd = dict(r)
        problems.append(pd)
    retests = []
    for r in db.execute(
        """SELECT r.*, u.department, e.title AS exam_title
           FROM retest_requests r JOIN users u ON u.id=r.user_id JOIN exams e ON e.id=r.exam_id
           ORDER BY CASE r.status WHEN 'PENDING' THEN 0 ELSE 1 END, r.created_at DESC"""
    ).fetchall():
        d = dict(r)
        d["display_id"] = anon_label(d["user_id"])
        retests.append(d)
    # Faculty sees student directory (Registration No as unique ID — NO name, email, or mobile)
    students = [
        {
            "id": r["id"],
            "display_id": actor_label_for_user(
                r["id"], r["role"], r["department"], r["roll_no"]
            ),
            "department": r["department"],
            "semester": r["semester"],
            "account_status": r["account_status"],
            "created_at": r["created_at"],
        }
        for r in db.execute(
            "SELECT id, role, department, semester, roll_no, account_status, created_at FROM users WHERE role='STUDENT' ORDER BY CASE account_status WHEN 'PENDING' THEN 0 ELSE 1 END, department, created_at DESC"
        ).fetchall()
    ]
    return render_template(
        "faculty.html",
        stats=stats,
        exams=exams,
        problems=problems,
        retests=retests,
        students=students,
        pending_students=pending_students,
    )


@views_bp.route("/faculty/exams/<exam_id>/results")
@faculty_required
def faculty_exam_results(exam_id: str):
    db = get_db()
    row = db.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
    if not row:
        return render_template("error.html", code=404, message="Exam not found."), 404
    exam = dict(row)
    exam["schedule_state"] = schedule_state(exam)
    exam["allowed_languages"] = json.loads(
        exam["allowed_languages_json"] or '["python","java","sql"]'
    )

    exam_probs = [
        dict(p)
        for p in db.execute(
            """SELECT p.id, p.title, p.problem_type, p.difficulty, COALESCE(ep.points_override, p.points) AS max_pts
               FROM exam_problems ep JOIN problems p ON p.id=ep.problem_id
               WHERE ep.exam_id=? ORDER BY ep.sort_order ASC""",
            (exam_id,),
        ).fetchall()
    ]
    total_exam_pts = sum(int(p["max_pts"] or 0) for p in exam_probs)

    att_rows = db.execute(
        """SELECT a.*, u.department, u.semester
           FROM attempts a JOIN users u ON u.id=a.user_id
           WHERE a.archived=0 AND a.exam_id=?
           ORDER BY a.total_score DESC, a.violation_count ASC, COALESCE(a.submitted_at, a.started_at) ASC""",
        (exam_id,),
    ).fetchall()

    attempts = []
    pcts = []
    dept_map: dict[str, list[float]] = {}
    bins = {"0-20%": 0, "21-40%": 0, "41-60%": 0, "61-80%": 0, "81-100%": 0}
    pass_count = 0
    flagged_count = 0
    total_viols = 0
    total_noise = 0

    all_attempts = []
    for r in att_rows:
        a = dict(r)
        a["display_id"] = anon_label(a["user_id"])
        all_attempts.append(a)
        if a["violation_count"] > 0 or a["status"] in (
            "CANCELLED_VIOLATION",
            "AUTO_SUBMITTED_VIOLATION",
            "FORCE_TERMINATED",
        ):
            flagged_count += 1
        total_viols += int(a["violation_count"] or 0)
        total_noise += int(a["noise_alerts"] or 0)

        if a["status"] in ("GRADING", "IN_PROGRESS"):
            continue
        a["rank"] = len(attempts) + 1
        denom = float(a["max_score"] or total_exam_pts or 1)
        pct = round(min(100.0, (float(a["total_score"] or 0) / denom) * 100.0), 1)
        a["pct"] = pct
        pcts.append(pct)
        if pct >= 40:
            pass_count += 1
        dept_map.setdefault(a["department"] or "GEN", []).append(pct)
        if pct <= 20:
            bins["0-20%"] += 1
        elif pct <= 40:
            bins["21-40%"] += 1
        elif pct <= 60:
            bins["41-60%"] += 1
        elif pct <= 80:
            bins["61-80%"] += 1
        else:
            bins["81-100%"] += 1

        # Compute elapsed duration
        dur_sec = 0
        try:
            st = datetime.fromisoformat((a["started_at"] or "").replace("Z", "+00:00"))
            en = datetime.fromisoformat(
                (a["submitted_at"] or now_iso()).replace("Z", "+00:00")
            )
            dur_sec = max(0, int((en - st).total_seconds()))
        except Exception:
            dur_sec = 0
        a["duration_sec"] = dur_sec
        attempts.append(a)

    # Per-question performance analysis
    q_stats = []
    for p in exam_probs:
        best_rows = db.execute(
            """SELECT user_id, MAX(score) AS best, MAX(CASE WHEN status='ACCEPTED' THEN 1 ELSE 0 END) AS solved
               FROM submissions WHERE attempt_id IN (SELECT id FROM attempts WHERE archived=0 AND exam_id=? AND status NOT IN ('GRADING','IN_PROGRESS')) AND problem_id=? GROUP BY user_id""",
            (exam_id, p["id"]),
        ).fetchall()
        attempted = len(best_rows)
        solved = sum(1 for b in best_rows if b["solved"])
        avg_q = (
            round(sum(float(b["best"] or 0) for b in best_rows) / attempted, 1)
            if attempted
            else 0.0
        )
        q_stats.append(
            {
                **p,
                "attempted": attempted,
                "solved": solved,
                "avg_score": avg_q,
                "solve_rate": (
                    round((solved / len(attempts)) * 100.0, 1) if attempts else 0.0
                ),
            }
        )

    dept_stats = [
        {
            "department": dept,
            "count": len(vals),
            "avg_pct": round(sum(vals) / len(vals), 1),
            "max_pct": round(max(vals), 1),
        }
        for dept, vals in sorted(dept_map.items())
    ]

    max_bin = max(bins.values()) if bins else 1
    distribution = [
        {
            "label": k,
            "count": v,
            "width": int(round((v / (max_bin or 1)) * 100)) if v else 0,
        }
        for k, v in bins.items()
    ]

    scores = [float(a["total_score"] or 0) for a in attempts]
    analysis = {
        "total_attempts": len(all_attempts),
        "pending": len(all_attempts) - len(attempts),
        "total_exam_pts": total_exam_pts,
        "avg_score": round(sum(scores) / len(scores), 1) if scores else 0.0,
        "max_score": round(max(scores), 1) if scores else 0.0,
        "min_score": round(min(scores), 1) if scores else 0.0,
        "avg_pct": round(sum(pcts) / len(pcts), 1) if pcts else 0.0,
        "pass_count": pass_count,
        "pass_rate": (
            round((pass_count / len(attempts)) * 100.0, 1) if attempts else 0.0
        ),
        "flagged_count": flagged_count,
        "total_violations": total_viols,
        "total_noise": total_noise,
        "distribution": distribution,
        "dept_stats": dept_stats,
        "q_stats": q_stats,
    }
    return render_template(
        "exam_results.html", exam=exam, attempts=attempts, all_attempts=all_attempts, analysis=analysis
    )


@views_bp.route("/admin")
@admin_required
def admin_portal():
    db = get_db()
    since_24h = (
        (datetime.now(timezone.utc) - timedelta(hours=24))
        .isoformat()
        .replace("+00:00", "Z")
    )
    pending_faculty = [
        {
            "id": r["id"],
            "display_id": actor_label_for_user(
                r["id"], r["role"], r["department"], r["roll_no"], r["name"]
            ),
            "department": r["department"],
            "created_at": r["created_at"],
        }
        for r in db.execute(
            "SELECT id, role, department, roll_no, name, created_at FROM users WHERE role='FACULTY' AND account_status='PENDING' ORDER BY created_at DESC"
        ).fetchall()
    ]
    pending_students = [
        {
            "id": r["id"],
            "display_id": actor_label_for_user(
                r["id"], r["role"], r["department"], r["roll_no"], r["name"]
            ),
            "department": r["department"],
            "semester": r["semester"],
            "created_at": r["created_at"],
        }
        for r in db.execute(
            "SELECT id, role, department, semester, roll_no, name, created_at FROM users WHERE role='STUDENT' AND account_status='PENDING' ORDER BY created_at DESC"
        ).fetchall()
    ]
    all_users = [
        {
            "id": r["id"],
            "display_id": (
                "ADMIN"
                if r["role"] == "ADMIN"
                else (
                    r["roll_no"]
                    or actor_label_for_user(r["id"], r["role"], r["department"])
                )
            ),
            "name": r["name"],
            "role": r["role"],
            "department": r["department"],
            "semester": r["semester"],
            "account_status": r["account_status"],
            "created_at": r["created_at"],
        }
        for r in db.execute(
            "SELECT id, role, department, semester, roll_no, name, account_status, created_at FROM users ORDER BY CASE role WHEN 'ADMIN' THEN 0 WHEN 'FACULTY' THEN 1 ELSE 2 END, CASE account_status WHEN 'PENDING' THEN 0 ELSE 1 END, created_at DESC"
        ).fetchall()
    ]
    audit_logs = [
        dict(r)
        for r in db.execute(
            "SELECT id, role, actor_label, department, event_type, status, details, ip_address, user_agent, created_at FROM audit_logs ORDER BY created_at DESC LIMIT 300"
        ).fetchall()
    ]
    event_types = [
        r[0]
        for r in db.execute(
            "SELECT DISTINCT event_type FROM audit_logs ORDER BY event_type ASC"
        ).fetchall()
    ]
    exams = []
    for r in db.execute("SELECT * FROM exams ORDER BY created_at DESC").fetchall():
        e = dict(r)
        e["schedule_state"] = schedule_state(e)
        e["attempt_count"] = db.execute(
            "SELECT COUNT(*) FROM attempts WHERE archived=0 AND exam_id=?", (e["id"],)
        ).fetchone()[0]
        e["violations_sum"] = db.execute(
            "SELECT COALESCE(SUM(violation_count),0) FROM attempts WHERE archived=0 AND exam_id=?",
            (e["id"],),
        ).fetchone()[0]
        exams.append(e)

    stats = {
        "total_users": len(all_users),
        "total_faculty": sum(1 for u in all_users if u["role"] == "FACULTY"),
        "total_students": sum(1 for u in all_users if u["role"] == "STUDENT"),
        "pending_faculty": len(pending_faculty),
        "pending_students": len(pending_students),
        "total_exams": len(exams),
        "total_problems": db.execute("SELECT COUNT(*) FROM problems").fetchone()[0],
        "total_logs": db.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0],
        "faculty_logins_24h": db.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE role='FACULTY' AND event_type='LOGIN_SUCCESS' AND created_at>=?",
            (since_24h,),
        ).fetchone()[0],
        "student_logins_24h": db.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE role='STUDENT' AND event_type='LOGIN_SUCCESS' AND created_at>=?",
            (since_24h,),
        ).fetchone()[0],
        "failed_logins_24h": db.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE event_type='LOGIN_FAILED' AND status='FAILED' AND created_at>=?",
            (since_24h,),
        ).fetchone()[0],
    }
    return render_template(
        "admin.html",
        stats=stats,
        pending_faculty=pending_faculty,
        pending_students=pending_students,
        users=all_users,
        audit_logs=audit_logs,
        event_types=event_types,
        exams=exams,
    )


@views_bp.route("/faculty/monitor/<exam_id>")
@faculty_required
def faculty_monitor(exam_id: str):
    db = get_db()
    row = db.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
    if not row:
        return render_template("error.html", code=404, message="Exam not found."), 404
    exam = dict(row)
    exam["schedule_state"] = schedule_state(exam)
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
    history = [
        {**dict(h), "display_id": anon_label(h["user_id"])}
        for h in db.execute(
            "SELECT h.*, u.department FROM attempt_history h JOIN users u ON u.id=h.user_id WHERE h.exam_id=? ORDER BY h.archived_at DESC",
            (exam_id,),
        ).fetchall()
    ]
    return render_template(
        "monitor.html", exam=exam, attempts=attempts, history=history
    )
