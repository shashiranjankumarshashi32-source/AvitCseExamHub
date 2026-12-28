"""Grading engine for the disposable worker. Do not expose it directly."""


from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from typing import Any

MAX_OUTPUT_CHARS = 64000
SQL_MAX_ROWS = 200
COMPILE_TIMEOUT_SEC = 12.0

_MAX_CONCURRENT = max(4, min(16, os.cpu_count() or 4))
_SEM = threading.Semaphore(_MAX_CONCURRENT)
_LOCK = threading.Lock()
_ACTIVE = 0
_QUEUED = 0
_LANG_CACHE: list[dict[str, Any]] | None = None

_FORBIDDEN_SQL = re.compile(
    r"\b(attach|detach|pragma|load_extension|vacuum|drop|alter|create|insert|update|delete|replace|truncate)\b",
    re.IGNORECASE,
)


def _bounded_process(args, *, cwd, env, timeout, input=None):
    # The worker runs on a size-limited tmpfs with a per-file Docker ulimit.
    # Read at most the display budget into the grader process.
    with tempfile.TemporaryFile(dir=cwd) as out, tempfile.TemporaryFile(dir=cwd) as err:
        p = subprocess.run(
            args,
            cwd=cwd,
            env=env,
            input=input,
            text=True,
            timeout=timeout,
            stdout=out,
            stderr=err,
        )
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(
            args,
            p.returncode,
            out.read(MAX_OUTPUT_CHARS).decode("utf8", "replace"),
            err.read(8000).decode("utf8", "replace"),
        )


def _cmd_exists(cmd: str, args: list[str]) -> bool:
    if not shutil.which(cmd):
        return False
    try:
        res = subprocess.run(
            [cmd, *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4,
        )
        return res.returncode == 0
    except Exception:
        return False


def get_available_languages() -> list[dict[str, Any]]:
    global _LANG_CACHE
    if _LANG_CACHE is not None:
        return _LANG_CACHE
    has_py = _cmd_exists("python", ["--version"]) or _cmd_exists(
        "python3", ["--version"]
    )
    py_cmd = "python" if _cmd_exists("python", ["--version"]) else "python3"
    has_java = _cmd_exists("javac", ["-version"]) and _cmd_exists("java", ["-version"])
    _LANG_CACHE = [
        {
            "id": "python",
            "label": "Python 3",
            "available": has_py,
            "cmd": py_cmd,
            "kind": "DSA",
        },
        {
            "id": "java",
            "label": "Java (JDK)",
            "available": has_java,
            "cmd": "java",
            "kind": "DSA",
        },
        {
            "id": "sql",
            "label": "SQL (SQLite)",
            "available": True,
            "cmd": "sqlite",
            "kind": "SQL",
        },
    ]
    return _LANG_CACHE


def get_runner_stats() -> dict[str, int]:
    with _LOCK:
        return {"active": _ACTIVE, "queued": _QUEUED, "max_concurrent": _MAX_CONCURRENT}


def _norm_output(text: str) -> str:
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip(" \t") for line in lines).strip()


def _norm_sql_output(text: str) -> str:
    out = []
    for line in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cleaned = " | ".join(cell.strip() for cell in line.split("|"))
        if cleaned and not re.match(r"^[-\s|+]+$", cleaned):
            out.append(cleaned)
    return "\n".join(out).strip()


def get_sql_schema_tables(seed_sql: str) -> list[dict[str, Any]]:
    if not seed_sql or not seed_sql.strip():
        return []
    conn = None
    try:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(seed_sql)
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        result = []
        for t in tables:
            name = t["name"]
            safe_name = name.replace('"', '""')
            cols = [
                {"name": c["name"], "type": c["type"] or "TEXT", "pk": bool(c["pk"])}
                for c in conn.execute(f'PRAGMA table_info("{safe_name}")').fetchall()
            ]
            rows = [
                dict(r)
                for r in conn.execute(
                    f'SELECT * FROM "{safe_name}" LIMIT 10'
                ).fetchall()
            ]
            result.append({"name": name, "columns": cols, "sampleRows": rows})
        return result
    except Exception:
        return []
    finally:
        if conn:
            conn.close()


def auto_generate_starter(
    problem_type: str = "DSA", title: str = "", topic: str = "", sql_schema: str = ""
) -> dict[str, str]:
    """Generate comment-only starter guidance so students write solutions from scratch."""
    safe_title = (title or "Problem").strip()
    safe_topic = (topic or "Algorithms").strip()

    if problem_type == "SQL":
        names = (
            ", ".join(
                re.findall(
                    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z_][a-zA-Z0-9_]*)",
                    sql_schema or "",
                    re.I,
                )
            )
            or "the problem table(s)"
        )
        return {"sql": (f"-- {safe_title}\n" f"-- Table(s): {names}\n" "SELECT \n")}

    return {
        "python": ("class Solution:\n" "    def solve(self):\n" "        pass\n"),
        "java": (
            "class Solution {\n"
            "    public void solve() {\n"
            "        \n"
            "    }\n"
            "}\n"
        ),
    }


def _execute_sql(
    code: str, test_cases: list[dict], max_score: float, default_schema: str
) -> dict[str, Any]:
    cleaned = re.sub(r"/\*[\s\S]*?\*/", " ", code or "")
    cleaned = re.sub(r"--.*$", " ", cleaned, flags=re.MULTILINE).strip()

    def err_res(msg: str) -> dict[str, Any]:
        return {
            "overallStatus": "COMPILE_ERROR",
            "compileError": msg,
            "passedCount": 0,
            "totalCount": len(test_cases),
            "score": 0,
            "maxScore": max_score,
            "totalTimeMs": 0,
            "results": [
                {
                    "index": i + 1,
                    "isSample": bool(tc.get("is_sample")),
                    "isSql": True,
                    "status": "COMPILE_ERROR",
                    "passed": False,
                    "timeMs": 0,
                    "stderr": msg,
                }
                for i, tc in enumerate(test_cases)
            ],
        }

    if not cleaned:
        return err_res("Please write a SQL query before running or submitting.")
    if _FORBIDDEN_SQL.search(cleaned):
        return err_res(
            "Only read-only SELECT / WITH queries are allowed in SQL evaluation."
        )
    if not re.match(r"^(select|with)\b", cleaned, re.IGNORECASE):
        return err_res("Query must start with SELECT or WITH.")

    query = re.sub(r";\s*$", "", cleaned).strip()
    results = []
    passed_cnt = 0
    total_w = 0.0
    earned_w = 0.0
    total_ms = 0
    first_fail = None

    for i, tc in enumerate(test_cases):
        w = max(1, int(tc.get("weight") or 1))
        total_w += w
        seed_sql = (tc.get("input") or "").strip() or default_schema
        t0 = time.perf_counter()
        conn = None
        try:
            conn = sqlite3.connect(":memory:")
            conn.row_factory = sqlite3.Row
            if hasattr(conn, "enable_load_extension"):
                conn.enable_load_extension(False)
            if seed_sql:
                conn.executescript(seed_sql)

            # Enforce strict read-only authorizer & 3s progress timeout after seeding
            deadline = time.monotonic() + 3.0
            conn.set_progress_handler(
                lambda: 1 if time.monotonic() > deadline else 0, 10000
            )

            def _sql_auth(action, arg1, arg2, db_name, trigger_name):
                if action == sqlite3.SQLITE_SELECT:
                    return sqlite3.SQLITE_OK
                if action == sqlite3.SQLITE_READ:
                    if arg1 and str(arg1).lower().startswith("sqlite_"):
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK
                if action == sqlite3.SQLITE_FUNCTION:
                    if str(arg2 or "").lower() in ("load_extension", "fts3_tokenizer"):
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK
                return sqlite3.SQLITE_DENY

            conn.set_authorizer(_sql_auth)
            cur = conn.execute(query)
            cols = [d[0] for d in (cur.description or [])]
            raw_rows = cur.fetchmany(SQL_MAX_ROWS)
            rows = [{c: row[idx] for idx, c in enumerate(cols)} for row in raw_rows]
            ms = int((time.perf_counter() - t0) * 1000)
            total_ms += ms

            header = " | ".join(cols)
            body_lines = [
                " | ".join("NULL" if r[c] is None else str(r[c]) for c in cols)
                for r in rows
            ]
            actual = "\n".join([header, *body_lines]) if cols else ""

            if tc.get("skipCompare"):
                status, passed = "EXECUTED", True
            else:
                exp_n = _norm_sql_output(tc.get("expected_output", ""))
                act_n = _norm_sql_output(actual)
                if exp_n == act_n:
                    status, passed = "PASSED", True
                else:
                    exp_lines = exp_n.split("\n")
                    act_lines = act_n.split("\n")
                    if (
                        len(exp_lines) >= 2
                        and len(exp_lines) == len(act_lines)
                        and exp_lines[1:] == act_lines[1:]
                    ):
                        status, passed = "PASSED", True
                    else:
                        status, passed = "WRONG_ANSWER", False

            stderr = ""
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            total_ms += ms
            status, passed, actual, cols, rows, stderr = (
                "RUNTIME_ERROR",
                False,
                "",
                [],
                [],
                str(exc),
            )
        finally:
            if conn:
                conn.close()

        if passed:
            passed_cnt += 1
            earned_w += w
        elif first_fail is None:
            first_fail = status

        is_sample = bool(tc.get("is_sample"))
        results.append(
            {
                "index": i + 1,
                "isSample": is_sample,
                "isSql": True,
                "status": status,
                "passed": passed,
                "timeMs": ms,
                "expectedOutput": (
                    tc.get("expected_output", "")
                    if is_sample and not tc.get("skipCompare")
                    else None
                ),
                "actualOutput": (
                    actual[:6000] if is_sample or tc.get("skipCompare") else None
                ),
                "columns": cols if is_sample or tc.get("skipCompare") else None,
                "rows": rows[:50] if is_sample or tc.get("skipCompare") else None,
                "stderr": stderr[:2000],
                "explanation": tc.get("explanation", "") if is_sample else None,
            }
        )

    if not test_cases:
        overall = "NO_TESTS"
    elif len(test_cases) == 1 and test_cases[0].get("skipCompare"):
        overall = first_fail or "EXECUTED"
    elif passed_cnt == len(test_cases):
        overall = "ACCEPTED"
    elif passed_cnt > 0:
        overall = "PARTIAL"
    else:
        overall = first_fail or "WRONG_ANSWER"

    score = round((earned_w / total_w) * max_score, 2) if total_w > 0 else 0
    return {
        "overallStatus": overall,
        "compileError": "",
        "passedCount": passed_cnt,
        "totalCount": len(test_cases),
        "score": score,
        "maxScore": max_score,
        "totalTimeMs": total_ms,
        "results": results,
    }


def _safe_env(cwd: str) -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", ""),
        "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
        "TEMP": cwd,
        "TMP": cwd,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def execute_against_cases(
    language: str,
    code: str,
    test_cases: list[dict],
    time_limit_ms: int = 4000,
    max_score: float = 20,
    sql_schema: str = "",
) -> dict[str, Any]:
    global _ACTIVE, _QUEUED

    if language == "sql":
        with _SEM:
            return _execute_sql(code, test_cases, max_score, sql_schema)

    if not code or not code.strip():
        return {
            "overallStatus": "EMPTY_CODE",
            "compileError": "Please write some code before running or submitting.",
            "passedCount": 0,
            "totalCount": len(test_cases),
            "score": 0,
            "maxScore": max_score,
            "totalTimeMs": 0,
            "results": [],
        }

    langs = {l["id"]: l for l in get_available_languages()}
    info = langs.get(language)
    if not info or not info["available"]:
        return {
            "overallStatus": "UNSUPPORTED_LANGUAGE",
            "compileError": f"Language '{language}' is not available. Use Python 3, Java, or SQL.",
            "passedCount": 0,
            "totalCount": len(test_cases),
            "score": 0,
            "maxScore": max_score,
            "totalTimeMs": 0,
            "results": [],
        }

    with _LOCK:
        _QUEUED += 1
    _SEM.acquire()
    with _LOCK:
        _QUEUED -= 1
        _ACTIVE += 1

    try:
        with tempfile.TemporaryDirectory(prefix="campusrank_py_") as work_dir:
            env = _safe_env(work_dir)
            if language == "python":
                py_src = code
                if (
                    re.search(r"\bclass\s+Solution\b", py_src)
                    and "__name__" not in py_src
                ):
                    py_src = (
                        py_src.rstrip()
                        + '\n\nif __name__ == "__main__":\n    Solution().solve()\n'
                    )
                src = os.path.join(work_dir, "solution.py")
                with open(src, "w", encoding="utf-8") as f:
                    f.write(py_src)
                cmd = [info["cmd"], "-I", src]
            elif language == "java":
                src_text = code
                if (
                    re.search(r"\bclass\s+Solution\b", src_text)
                    and not re.search(r"\bclass\s+Main\b", src_text)
                    and not re.search(r"\bpublic\s+static\s+void\s+main\b", src_text)
                ):
                    if "import java.util." not in src_text:
                        src_text = "import java.util.*;\n" + src_text
                    src_text = (
                        src_text.rstrip()
                        + "\n\npublic class Main {\n    public static void main(String[] args) {\n        new Solution().solve();\n    }\n}\n"
                    )
                elif not re.search(r"\bclass\s+Main\b", src_text):
                    m = re.search(
                        r"public\s+class\s+([A-Za-z_][A-Za-z0-9_]*)", src_text
                    )
                    if m:
                        src_text = re.sub(rf"\b{m.group(1)}\b", "Main", src_text)
                src = os.path.join(work_dir, "Main.java")
                with open(src, "w", encoding="utf-8") as f:
                    f.write(src_text)
                try:
                    comp = _bounded_process(
                        ["javac", "-encoding", "UTF-8", src],
                        cwd=work_dir,
                        env=env,
                        timeout=COMPILE_TIMEOUT_SEC,
                    )
                except subprocess.TimeoutExpired:
                    return {
                        "overallStatus": "COMPILE_ERROR",
                        "compileError": "Java compilation timed out.",
                        "passedCount": 0,
                        "totalCount": len(test_cases),
                        "score": 0,
                        "maxScore": max_score,
                        "totalTimeMs": 0,
                        "results": [],
                    }
                if comp.returncode != 0:
                    return {
                        "overallStatus": "COMPILE_ERROR",
                        "compileError": (
                            comp.stderr or comp.stdout or "Compilation failed."
                        )[:4000],
                        "passedCount": 0,
                        "totalCount": len(test_cases),
                        "score": 0,
                        "maxScore": max_score,
                        "totalTimeMs": 0,
                        "results": [],
                    }
                cmd = ["java", "-Xmx128m", "-cp", work_dir, "Main"]
            else:
                return {
                    "overallStatus": "UNSUPPORTED_LANGUAGE",
                    "compileError": "Unsupported language.",
                    "passedCount": 0,
                    "totalCount": len(test_cases),
                    "score": 0,
                    "maxScore": max_score,
                    "totalTimeMs": 0,
                    "results": [],
                }

            timeout_sec = max(0.5, min(10.0, (time_limit_ms or 4000) / 1000.0))
            results = []
            passed_cnt = 0
            total_w = 0.0
            earned_w = 0.0
            total_ms = 0
            first_fail = None

            for i, tc in enumerate(test_cases):
                w = max(1, int(tc.get("weight") or 1))
                total_w += w
                t0 = time.perf_counter()
                try:
                    proc = _bounded_process(
                        cmd,
                        input=str(tc.get("input") or ""),
                        cwd=work_dir,
                        env=env,
                        timeout=timeout_sec,
                    )
                    ms = int((time.perf_counter() - t0) * 1000)
                    stdout = (proc.stdout or "")[:MAX_OUTPUT_CHARS]
                    stderr = (proc.stderr or "")[:2000]
                    if proc.returncode != 0:
                        status, passed = "RUNTIME_ERROR", False
                    elif tc.get("skipCompare"):
                        status, passed = "EXECUTED", True
                    elif _norm_output(stdout) == _norm_output(
                        tc.get("expected_output", "")
                    ):
                        status, passed = "PASSED", True
                    else:
                        status, passed = "WRONG_ANSWER", False
                except subprocess.TimeoutExpired:
                    ms = int(timeout_sec * 1000)
                    stdout, stderr, status, passed = (
                        "",
                        "Time limit exceeded.",
                        "TIME_LIMIT_EXCEEDED",
                        False,
                    )

                total_ms += ms
                if passed:
                    passed_cnt += 1
                    earned_w += w
                elif first_fail is None:
                    first_fail = status

                is_sample = bool(tc.get("is_sample"))
                results.append(
                    {
                        "index": i + 1,
                        "isSample": is_sample,
                        "status": status,
                        "passed": passed,
                        "timeMs": ms,
                        "input": (
                            tc.get("input", "")
                            if is_sample or tc.get("skipCompare")
                            else None
                        ),
                        "expectedOutput": (
                            tc.get("expected_output", "")
                            if is_sample and not tc.get("skipCompare")
                            else None
                        ),
                        "actualOutput": (
                            stdout[:6000]
                            if is_sample or tc.get("skipCompare")
                            else None
                        ),
                        "stderr": (
                            stderr if is_sample or status == "COMPILE_ERROR" else ""
                        ),
                        "explanation": tc.get("explanation", "") if is_sample else None,
                    }
                )

            if not test_cases:
                overall = "NO_TESTS"
            elif len(test_cases) == 1 and test_cases[0].get("skipCompare"):
                overall = first_fail or "EXECUTED"
            elif passed_cnt == len(test_cases):
                overall = "ACCEPTED"
            elif passed_cnt > 0:
                overall = "PARTIAL"
            else:
                overall = first_fail or "WRONG_ANSWER"

            score = round((earned_w / total_w) * max_score, 2) if total_w > 0 else 0
            return {
                "overallStatus": overall,
                "compileError": "",
                "passedCount": passed_cnt,
                "totalCount": len(test_cases),
                "score": score,
                "maxScore": max_score,
                "totalTimeMs": total_ms,
                "results": results,
            }
    finally:
        with _LOCK:
            _ACTIVE = max(0, _ACTIVE - 1)
        _SEM.release()
