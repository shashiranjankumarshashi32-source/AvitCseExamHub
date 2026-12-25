"""SQLite database layer tuned for ~1,000 concurrent college users + privacy helpers."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone

from contextvars import ContextVar

_db_ctx: ContextVar = ContextVar("_db_ctx", default=None)
DEFAULT_SQLITE_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", "campusrank_py.sqlite"))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def new_id(prefix: str = "") -> str:
    tok = secrets.token_hex(8)
    return f"{prefix}_{tok}" if prefix else tok


def anon_label(user_id: str) -> str:
    """Anonymize candidate identity for privacy-protected faculty/admin views."""
    digest = hashlib.sha256(str(user_id or "anon").encode("utf-8")).hexdigest()[:6].upper()
    return f"CAND-{digest}"


def actor_label_for_user(
    user_id: str | None,
    role: str | None = None,
    department: str | None = None,
    roll_no: str | None = None,
    name: str | None = None,
) -> str:
    """Return the user's unique ID (Registration No for Student, Faculty ID for Faculty) + name for Admin."""
    if not user_id:
        return "UNKNOWN"
    r = (role or "").upper()
    if r == "ADMIN":
        return "ADMIN"
    clean_roll = str(roll_no or "").strip().upper()
    clean_name = str(name or "").strip()
    if clean_roll:
        return f"{clean_roll} ({clean_name})" if clean_name else clean_roll
    digest = hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()[:6].upper()
    if r == "FACULTY":
        dept = (department or "GEN").upper()[:6]
        base = f"FAC-{dept}-{digest[:4]}"
        return f"{base} ({clean_name})" if clean_name else base
    base = f"CAND-{digest}"
    return f"{base} ({clean_name})" if clean_name else base


def log_audit(
    db: sqlite3.Connection,
    *,
    user_id: str | None = None,
    role: str = "UNKNOWN",
    actor_label: str = "UNKNOWN",
    department: str = "",
    event_type: str,
    status: str = "INFO",
    details: str = "",
    ip_address: str = "",
    user_agent: str = "",
) -> None:
    """Record a login or administrative audit event safely."""
    safe_status = status if status in ("SUCCESS", "FAILED", "INFO") else "INFO"
    db.execute(
        """INSERT INTO audit_logs (
            id, user_id, role, actor_label, department, event_type, status,
            details, ip_address, user_agent, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            new_id("aud"), user_id, (role or "UNKNOWN").upper()[:16],
            (actor_label or "UNKNOWN")[:32], (department or "")[:16],
            (event_type or "EVENT").upper()[:40], safe_status,
            str(details or "")[:240], str(ip_address or "")[:64],
            str(user_agent or "")[:160], now_iso(),
        ),
    )


class _DualRow(dict):
    """Row object supporting both dict key ('col') and integer index (0) access."""
    def __init__(self, cols: list[str], vals: tuple):
        super().__init__(zip(cols, vals))
        self._vals = vals

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._vals[key]
        return super().__getitem__(key)


class _PgCursorWrap:
    def __init__(self, cur):
        self._cur = cur
        self._cols = [d.name for d in (cur.description or [])]

    def fetchone(self):
        r = self._cur.fetchone()
        return _DualRow(self._cols, r) if r is not None else None

    def fetchall(self):
        return [_DualRow(self._cols, r) for r in self._cur.fetchall()]


def _to_pg_sql(sql: str) -> str:
    out: list[str] = []
    i, n = 0, len(sql)
    in_sq = in_dq = False
    while i < n:
        ch = sql[i]
        if ch == "'" and not in_dq:
            in_sq = not in_sq
            out.append(ch)
        elif ch == '"' and not in_sq:
            in_dq = not in_dq
            out.append(ch)
        elif ch == "?" and not in_sq and not in_dq:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    s = "".join(out)
    if re.search(r"INSERT\s+OR\s+IGNORE\s+INTO", s, re.I):
        s = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO", s, flags=re.I)
        if "ON CONFLICT" not in s.upper():
            s = s.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    return s


class _PgConn:
    def __init__(self, dsn: str):
        import psycopg
        if dsn.startswith("postgres://"):
            dsn = "postgresql://" + dsn[len("postgres://"):]
        self._conn = psycopg.connect(dsn)

    def execute(self, sql: str, params=()):
        cur = self._conn.cursor()
        cur.execute(_to_pg_sql(sql), params or ())
        return _PgCursorWrap(cur)

    def executemany(self, sql: str, seq):
        cur = self._conn.cursor()
        cur.executemany(_to_pg_sql(sql), seq)
        return _PgCursorWrap(cur)

    def executescript(self, script: str):
        cur = self._conn.cursor()
        for stmt in script.split(";"):
            st = stmt.strip()
            if st:
                cur.execute(st)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def _using_pg() -> bool:
    url = os.environ.get("DATABASE_URL", "").strip()
    return url.startswith("postgres://") or url.startswith("postgresql://")


def get_db():
    db = _db_ctx.get()
    if db is None:
        if _using_pg():
            db = _PgConn(os.environ["DATABASE_URL"].strip())
        else:
            os.makedirs(os.path.dirname(DEFAULT_SQLITE_PATH), exist_ok=True)
            conn = sqlite3.connect(
                DEFAULT_SQLITE_PATH,
                timeout=15.0,
                detect_types=sqlite3.PARSE_DECLTYPES,
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA busy_timeout = 10000;")
            conn.execute("PRAGMA cache_size = -64000;")
            conn.execute("PRAGMA temp_store = MEMORY;")
            db = conn
        _db_ctx.set(db)
    return db


def close_db(e=None) -> None:
    db = _db_ctx.get()
    if db is not None:
        _db_ctx.set(None)
        db.close()


def init_db() -> None:
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('STUDENT', 'FACULTY', 'ADMIN')),
            roll_no TEXT DEFAULT '',
            mobile TEXT DEFAULT '',
            department TEXT DEFAULT 'CSE',
            semester TEXT DEFAULT '4',
            year TEXT DEFAULT '2',
            section TEXT DEFAULT 'A',
            account_status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (account_status IN ('ACTIVE', 'PENDING', 'REJECTED')),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS problems (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            problem_type TEXT NOT NULL DEFAULT 'DSA' CHECK (problem_type IN ('DSA', 'SQL')),
            difficulty TEXT NOT NULL CHECK (difficulty IN ('Easy', 'Medium', 'Hard')),
            topic TEXT NOT NULL DEFAULT 'Algorithms',
            points INTEGER NOT NULL DEFAULT 20,
            time_limit_ms INTEGER NOT NULL DEFAULT 4000,
            description TEXT NOT NULL,
            input_format TEXT NOT NULL DEFAULT '',
            output_format TEXT NOT NULL DEFAULT '',
            constraints TEXT NOT NULL DEFAULT '',
            sql_schema TEXT NOT NULL DEFAULT '',
            starter_code_json TEXT NOT NULL,
            is_practice_visible INTEGER NOT NULL DEFAULT 1,
            created_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS test_cases (
            id TEXT PRIMARY KEY,
            problem_id TEXT NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
            input TEXT NOT NULL,
            expected_output TEXT NOT NULL,
            is_sample INTEGER NOT NULL DEFAULT 0,
            explanation TEXT NOT NULL DEFAULT '',
            weight INTEGER NOT NULL DEFAULT 1,
            sort_order INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS exams (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            instructions TEXT NOT NULL DEFAULT '',
            duration_minutes INTEGER NOT NULL DEFAULT 60,
            start_at TEXT,
            end_at TEXT,
            status TEXT NOT NULL DEFAULT 'PUBLISHED' CHECK (status IN ('DRAFT', 'PUBLISHED', 'CLOSED')),
            allowed_languages_json TEXT NOT NULL DEFAULT '["python","java","sql"]',
            proctoring_enabled INTEGER NOT NULL DEFAULT 1,
            max_violations INTEGER NOT NULL DEFAULT 3,
            require_fullscreen INTEGER NOT NULL DEFAULT 1,
            require_camera INTEGER NOT NULL DEFAULT 1,
            require_mic INTEGER NOT NULL DEFAULT 1,
            block_copy_paste INTEGER NOT NULL DEFAULT 1,
            block_devtools INTEGER NOT NULL DEFAULT 1,
            show_leaderboard INTEGER NOT NULL DEFAULT 0,
            show_results INTEGER NOT NULL DEFAULT 1,
            target_dept TEXT NOT NULL DEFAULT 'ALL',
            target_semester TEXT NOT NULL DEFAULT 'ALL',
            created_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS exam_problems (
            exam_id TEXT NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
            problem_id TEXT NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
            points_override INTEGER,
            sort_order INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (exam_id, problem_id)
        );

        CREATE TABLE IF NOT EXISTS attempts (
            id TEXT PRIMARY KEY,
            exam_id TEXT NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN (
                'IN_PROGRESS', 'SUBMITTED', 'AUTO_SUBMITTED_TIME',
                'AUTO_SUBMITTED_VIOLATION', 'CANCELLED_VIOLATION', 'FORCE_TERMINATED'
            )),
            started_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            submitted_at TEXT,
            violation_count INTEGER NOT NULL DEFAULT 0,
            total_score REAL NOT NULL DEFAULT 0,
            max_score REAL NOT NULL DEFAULT 0,
            termination_reason TEXT DEFAULT '',
            cam_status TEXT DEFAULT 'OFF',
            mic_status TEXT DEFAULT 'OFF',
            noise_alerts INTEGER NOT NULL DEFAULT 0,
            last_heartbeat_at TEXT,
            UNIQUE (exam_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS code_drafts (
            attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
            problem_id TEXT NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
            language TEXT NOT NULL,
            code TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (attempt_id, problem_id, language)
        );

        CREATE TABLE IF NOT EXISTS submissions (
            id TEXT PRIMARY KEY,
            attempt_id TEXT REFERENCES attempts(id) ON DELETE CASCADE,
            exam_id TEXT REFERENCES exams(id) ON DELETE SET NULL,
            problem_id TEXT NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            language TEXT NOT NULL,
            code TEXT NOT NULL,
            status TEXT NOT NULL,
            passed_count INTEGER NOT NULL DEFAULT 0,
            total_count INTEGER NOT NULL DEFAULT 0,
            score REAL NOT NULL DEFAULT 0,
            max_score REAL NOT NULL DEFAULT 0,
            execution_ms INTEGER NOT NULL DEFAULT 0,
            time_taken_sec INTEGER NOT NULL DEFAULT 0,
            results_json TEXT NOT NULL DEFAULT '[]',
            is_auto_graded INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS proctor_events (
            id TEXT PRIMARY KEY,
            attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
            exam_id TEXT NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'INFO' CHECK (severity IN ('INFO', 'WARN', 'CRITICAL')),
            counts_as_violation INTEGER NOT NULL DEFAULT 0,
            details TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS retest_requests (
            id TEXT PRIMARY KEY,
            exam_id TEXT NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
            attempt_id TEXT,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
            faculty_note TEXT DEFAULT '',
            previous_status TEXT DEFAULT '',
            previous_score REAL NOT NULL DEFAULT 0,
            max_score REAL NOT NULL DEFAULT 0,
            previous_violations INTEGER NOT NULL DEFAULT 0,
            reviewed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            reviewed_at TEXT
        );

        CREATE TABLE IF NOT EXISTS attempt_history (
            id TEXT PRIMARY KEY,
            exam_id TEXT NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            old_attempt_id TEXT,
            attempt_number INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL,
            total_score REAL NOT NULL DEFAULT 0,
            max_score REAL NOT NULL DEFAULT 0,
            violation_count INTEGER NOT NULL DEFAULT 0,
            termination_reason TEXT DEFAULT '',
            retest_reason TEXT DEFAULT '',
            started_at TEXT,
            submitted_at TEXT,
            archived_at TEXT NOT NULL,
            approved_by TEXT REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id TEXT PRIMARY KEY,
            user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            role TEXT NOT NULL DEFAULT 'UNKNOWN',
            actor_label TEXT NOT NULL DEFAULT 'UNKNOWN',
            department TEXT DEFAULT '',
            event_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'INFO' CHECK (status IN ('SUCCESS', 'FAILED', 'INFO')),
            details TEXT DEFAULT '',
            ip_address TEXT DEFAULT '',
            user_agent TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS password_resets (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            otp_code TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            expires_at TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_users_role_dept ON users(role, department);
        CREATE INDEX IF NOT EXISTS idx_exams_status_sched ON exams(status, start_at, end_at);
        CREATE INDEX IF NOT EXISTS idx_attempts_exam ON attempts(exam_id);
        CREATE INDEX IF NOT EXISTS idx_attempts_user ON attempts(user_id);
        CREATE INDEX IF NOT EXISTS idx_subs_attempt ON submissions(attempt_id);
        CREATE INDEX IF NOT EXISTS idx_subs_prob_user ON submissions(problem_id, user_id, score DESC);
        CREATE INDEX IF NOT EXISTS idx_events_attempt ON proctor_events(attempt_id);
        CREATE INDEX IF NOT EXISTS idx_retest_exam_user ON retest_requests(exam_id, user_id);
        CREATE INDEX IF NOT EXISTS idx_history_exam_user ON attempt_history(exam_id, user_id);
        CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_role ON audit_logs(role, event_type);
        """
    )

    # Safe migrations for existing SQLite databases
    if not _using_pg():
        def add_col(table: str, col: str, ddl: str) -> None:
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", table) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", col):
                raise ValueError("Invalid identifier")
            cols = [r["name"] for r in db.execute(f"PRAGMA table_info({table})").fetchall()]
            if col not in cols:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

        add_col("users", "account_status", "TEXT NOT NULL DEFAULT 'ACTIVE'")
        add_col("users", "year", "TEXT DEFAULT '2'")
        add_col("users", "section", "TEXT DEFAULT 'A'")
        add_col("password_resets", "attempts", "INTEGER NOT NULL DEFAULT 0")
        add_col("exams", "target_dept", "TEXT NOT NULL DEFAULT 'ALL'")
        add_col("exams", "target_semester", "TEXT NOT NULL DEFAULT 'ALL'")

        # Migrate existing users table if CHECK constraint lacks 'ADMIN'
        users_sql_row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
        if users_sql_row and "'ADMIN'" not in (users_sql_row["sql"] or ""):
            db.commit()
            db.execute("PRAGMA foreign_keys = OFF;")
            db.executescript(
                """
                CREATE TABLE users_new (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('STUDENT', 'FACULTY', 'ADMIN')),
                    roll_no TEXT DEFAULT '',
                    mobile TEXT DEFAULT '',
                    department TEXT DEFAULT 'CSE',
                    semester TEXT DEFAULT '4',
                    account_status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (account_status IN ('ACTIVE', 'PENDING', 'REJECTED')),
                    created_at TEXT NOT NULL
                );
                INSERT INTO users_new (id, name, email, password_hash, role, roll_no, mobile, department, semester, account_status, created_at)
                SELECT id, name, email, password_hash, role, roll_no, mobile, department, semester, account_status, created_at FROM users;
                DROP TABLE users;
                ALTER TABLE users_new RENAME TO users;
                CREATE TABLE IF NOT EXISTS password_resets (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            otp_code TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            expires_at TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_users_role_dept ON users(role, department);
                """
            )
            db.execute("PRAGMA foreign_keys = ON;")

    db.commit()
