"""Copy a consistent SQLite backup into an EMPTY, initialized v3 PostgreSQL database."""

import argparse
import os
from pathlib import Path
import sqlite3
from psycopg import connect, sql
from dotenv import load_dotenv

TABLES = "users problems test_cases exams exam_problems attempts code_drafts submissions proctor_events retest_requests attempt_history audit_logs grading_jobs".split()


def migrate(path, dsn, apply=False):
    with connect(dsn) as pg:
        source = sqlite3.connect(
            path.resolve(strict=True).as_uri() + "?mode=ro", uri=True
        )
        try:
            source.execute("BEGIN")
            if (
                source.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or source.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("Source failed integrity checks")
            old = {
                r[0]
                for r in source.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if not set(TABLES[:-1]) <= old:
                raise ValueError("Required source tables missing")
            pending = {row[0] for row in source.execute("SELECT id FROM attempts WHERE status='GRADING'")}
            jobs = set()
            if "grading_jobs" in old:
                for aid, target in source.execute("SELECT attempt_id,target_status FROM grading_jobs"):
                    if target not in {"SUBMITTED", "AUTO_SUBMITTED_TIME", "AUTO_SUBMITTED_VIOLATION",
                                      "CANCELLED_VIOLATION", "FORCE_TERMINATED"}:
                        raise ValueError("Invalid grading target")
                    jobs.add(aid)
            if jobs != pending:
                raise ValueError("GRADING attempts must match durable grading jobs exactly")
            for table, key in (("submissions","attempt_id"), ("proctor_events","attempt_id"),
                               ("retest_requests","attempt_id"), ("attempt_history","old_attempt_id")):
                practice = "AND NOT (s.attempt_id IS NULL AND s.exam_id IS NULL)" if table == "submissions" else ""
                if source.execute(f"""SELECT 1 FROM {table} s LEFT JOIN attempts a
                    ON a.id=s.{key} AND a.user_id=s.user_id AND a.exam_id=s.exam_id
                    WHERE a.id IS NULL {practice} LIMIT 1""").fetchone():
                    raise ValueError("Invalid attempt reference in " + table)
            names = sql.SQL(",").join(map(sql.Identifier, TABLES + ["password_resets"]))
            pg.execute(
                sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE NOWAIT").format(names)
            )
            for t in TABLES + ["password_resets"]:
                if pg.execute(
                    sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(t))
                ).fetchone():
                    raise ValueError("Target must be empty: " + t)
            for t in TABLES:
                if t not in old:
                    continue
                cur = source.execute('SELECT * FROM "' + t + '"')
                cols = [a[0] for a in cur.description]
                table = sql.Identifier(t)
                names = sql.SQL(",").join(map(sql.Identifier, cols))
                stmt = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    table, names, sql.SQL(",").join([sql.Placeholder()] * len(cols))
                )
                while batch := cur.fetchmany(500):
                    pg.cursor().executemany(stmt, batch)
                a = source.execute('SELECT COUNT(*) FROM "' + t + '"').fetchone()[0]
                b = pg.execute(
                    sql.SQL("SELECT COUNT(*) FROM {}").format(table)
                ).fetchone()[0]
                if a != b:
                    raise ValueError("Count mismatch")
                print(t, b)
            for t in ["attempts", "attempt_history", "submissions"]:
                score = "score" if t == "submissions" else "total_score"
                q = f"SELECT id,{score},max_score FROM {t} ORDER BY id"
                if dict(
                    (i, (round(x, 2), round(y, 2))) for i, x, y in source.execute(q)
                ) != dict((i, (round(x, 2), round(y, 2))) for i, x, y in pg.execute(q)):
                    raise ValueError("Score mismatch: " + t)
            if not apply:
                pg.rollback()
                print("Dry run rolled back. Use --apply after checking the output.")
        finally:
            source.close()


if __name__ == "__main__":
    load_dotenv()
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    migrate(args.source, os.environ["DATABASE_URL"], args.apply)
