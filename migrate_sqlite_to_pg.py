"""One-time migration: copy all data from SQLite to local PostgreSQL and remove SQLite DB."""
from __future__ import annotations

import os
import sqlite3
from urllib.parse import urlparse

import psycopg
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQLITE_PATH = os.path.join(BASE_DIR, "data", "campusrank_py.sqlite")
DSN = os.environ.get("DATABASE_URL", "").strip()

if not DSN.startswith(("postgres://", "postgresql://")):
    raise SystemExit("ERROR: Set DATABASE_URL in .env first (postgresql://postgres:PASSWORD@127.0.0.1:5432/avitcse_examhub)")
if "YOUR_POSTGRES_PASSWORD" in DSN:
    raise SystemExit("ERROR: Replace YOUR_POSTGRES_PASSWORD in .env with your actual PostgreSQL password.")

# 1. Create target database if it doesn't exist
parsed = urlparse(DSN)
db_name = parsed.path.lstrip("/") or "avitcse_examhub"
admin_dsn = DSN.rsplit("/", 1)[0] + "/postgres"
with psycopg.connect(admin_dsn, autocommit=True) as aconn:
    exists = aconn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)).fetchone()
    if not exists:
        aconn.execute(f'CREATE DATABASE "{db_name}"')
        print(f"Created PostgreSQL database: {db_name}")

# 2. Initialize PostgreSQL schema using app.create_app()
from app import create_app
app = create_app()

if not os.path.exists(SQLITE_PATH):
    print("No SQLite file found at", SQLITE_PATH, "— PostgreSQL is already initialized and ready!")
    raise SystemExit(0)

# 3. Copy all tables from SQLite -> PostgreSQL
TABLES = [
    "users",
    "problems",
    "test_cases",
    "exams",
    "exam_problems",
    "attempts",
    "code_drafts",
    "submissions",
    "proctor_events",
    "retest_requests",
    "attempt_history",
    "audit_logs",
    "password_resets",
]

sq = sqlite3.connect(SQLITE_PATH)
sq.row_factory = sqlite3.Row

with psycopg.connect(DSN) as pg:
    for tbl in TABLES:
        rows = sq.execute(f"SELECT * FROM {tbl}").fetchall()
        if not rows:
            print(f"  {tbl}: 0 rows")
            continue
        cols = rows[0].keys()
        col_list = ", ".join(cols)
        placeholders = ", ".join(["%s"] * len(cols))
        sql = f"INSERT INTO {tbl} ({col_list}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"
        pg.cursor().executemany(sql, [tuple(r[c] for c in cols) for r in rows])
        print(f"  {tbl}: copied {len(rows)} row(s)")
    pg.commit()
sq.close()

# 4. Remove local SQLite database files
for ext in ("", "-wal", "-shm"):
    p = SQLITE_PATH + ext
    if os.path.exists(p):
        os.remove(p)
        print("Removed SQLite file:", p)

print("\nDONE! AvitCseExamHub is now running 100% on local PostgreSQL.")
