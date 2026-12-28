"""Web-side client. Student submissions are never executed by the web process."""

import json
import os
import urllib.request
from functools import lru_cache


class JudgeUnavailable(RuntimeError):
    pass


def _post(payload, timeout=100):
    url = os.getenv("JUDGE_URL", "http://127.0.0.1:8791").rstrip("/")
    token = os.getenv("JUDGE_TOKEN", "")
    if len(token) < 32:
        raise JudgeUnavailable()
    data = json.dumps(payload, ensure_ascii=False).encode()
    req = urllib.request.Request(
        url + "/grade",
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token,
        },
    )
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            req, timeout=timeout
        ) as res:
            return json.loads(res.read(4 * 1024 * 1024))
    except (ValueError, OSError) as exc:
        raise JudgeUnavailable() from exc


def ready():
    try:
        return bool(_post({"operation": "ready"}, 4)["ok"])
    except (JudgeUnavailable, KeyError):
        return False


def get_runner_stats():
    return {"mode": "isolated-worker"}


def get_available_languages():
    return [
        {"id": key, "label": label, "kind": kind, "available": True}
        for key, label, kind in (
            ("python", "Python 3", "DSA"),
            ("java", "Java (JDK)", "DSA"),
            ("sql", "SQL (SQLite)", "SQL"),
        )
    ]


@lru_cache(maxsize=64)
def _preview(schema):
    return _post({"operation": "schema", "schema": schema}, 15)


def get_sql_schema_tables(schema):
    if not schema:
        return []
    try:
        return _preview(schema)
    except JudgeUnavailable:
        return []


def execute_against_cases(
    language, code, test_cases, time_limit_ms, max_score, sql_schema
):
    if language not in ("sql", "python", "java") or len(code) > 100000:
        raise ValueError("Unsupported program")
    result = _post(
        {
            "operation": "grade",
            "args": [language, code, test_cases, time_limit_ms, max_score, sql_schema],
        }
    )
    if not isinstance(result, dict) or "overallStatus" not in result:
        raise JudgeUnavailable()
    return result
