"""Token-shingle Jaccard similarity detector for exam plagiarism checks."""
from __future__ import annotations

import re
from typing import Any

from .db import anon_label

_STOP_WORDS = {
    "import", "from", "def", "return", "public", "private", "static", "void",
    "class", "new", "int", "long", "double", "float", "string", "boolean",
    "char", "true", "false", "null", "none", "self", "if", "else", "elif",
    "for", "while", "break", "continue", "try", "except", "finally", "print",
    "system", "out", "println", "main", "args", "scanner", "util", "java",
    "sys", "select", "where", "order", "group", "by", "limit", "as", "and", "or",
}

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[{}()\[\];:,.+\-*/%=<>!&|^~?]+")


def _tokenize(code: str) -> list[str]:
    s = re.sub(r"/\*[\s\S]*?\*/", " ", code or "")
    s = re.sub(r"//.*$", " ", s, flags=re.MULTILINE)
    s = re.sub(r"#.*$", " ", s, flags=re.MULTILINE)
    s = re.sub(r"--.*$", " ", s, flags=re.MULTILINE)
    s = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', " STR ", s)
    s = re.sub(r"\b\d+(?:\.\d+)?\b", " NUM ", s)
    out = []
    for raw in _TOKEN_RE.findall(s):
        t = raw.lower()
        if t in ("str", "num"):
            out.append(t)
        elif re.match(r"^[a-z_][a-z0-9_]*$", t) and t not in _STOP_WORDS:
            out.append("id")
        else:
            out.append(t)
    return out


def _shingles(tokens: list[str], k: int = 4) -> set[str]:
    if len(tokens) < k:
        return {"|".join(tokens)} if tokens else set()
    return {"|".join(tokens[i : i + k]) for i in range(len(tokens) - k + 1)}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def compute_similarity_pairs(submissions: list[dict[str, Any]], threshold: float = 0.65) -> list[dict[str, Any]]:
    by_problem: dict[str, dict[str, dict[str, Any]]] = {}
    for sub in submissions:
        code = sub.get("code") or ""
        if len(code.strip()) < 35:
            continue
        pid = sub["problem_id"]
        uid = sub["user_id"]
        by_problem.setdefault(pid, {})
        prev = by_problem[pid].get(uid)
        if prev is None or sub["score"] >= prev["score"]:
            by_problem[pid][uid] = {**sub, "shingles": _shingles(_tokenize(code))}

    pairs: list[dict[str, Any]] = []
    for user_map in by_problem.values():
        items = list(user_map.values())
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                sim = _jaccard(a["shingles"], b["shingles"])
                if sim >= threshold:
                    pairs.append({
                        "problem_id": a["problem_id"],
                        "problem_title": a["problem_title"],
                        "similarity": round(sim * 100, 1),
                        "candidate_a": {
                            "display_id": anon_label(a["user_id"]),
                            "department": a.get("department", ""),
                            "language": a["language"],
                            "score": a["score"],
                            "code": a["code"],
                        },
                        "candidate_b": {
                            "display_id": anon_label(b["user_id"]),
                            "department": b.get("department", ""),
                            "language": b["language"],
                            "score": b["score"],
                            "code": b["code"],
                        },
                    })
    pairs.sort(key=lambda p: p["similarity"], reverse=True)
    return pairs
