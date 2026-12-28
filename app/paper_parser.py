"""Question Paper Extractor & Converter for CampusRank.

Extracts text from uploaded .docx, .txt, .md, .csv, .json, and selectable-text .pdf files
(pure Python standard library — zero external packages required) and converts numbered
question blocks into structured DSA (Python/Java) or SQL problems ready for Practice Arena.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET
from typing import Any


def extract_text_from_docx(raw_bytes: bytes) -> str:
    """Extract paragraphs and tables from a Microsoft Word (.docx) file."""
    max_xml = 10 * 1024 * 1024
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Invalid .docx file: missing word/document.xml")
        info = zf.getinfo("word/document.xml")
        if info.file_size > max_xml:
            raise ValueError("Document XML exceeds maximum allowed size.")
        chunks = []
        total = 0
        with zf.open(info, "r") as f:
            while True:
                buf = f.read(65536)
                if not buf:
                    break
                total += len(buf)
                if total > max_xml:
                    raise ValueError("Document XML exceeds maximum allowed decompressed size.")
                chunks.append(buf)
        xml_bytes = b"".join(chunks)
    if b"<!DOCTYPE" in xml_bytes[:4096] or b"<!ENTITY" in xml_bytes[:4096]:
        raise ValueError("Unsafe XML DTD declarations are not allowed.")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    lines: list[str] = []
    for p in root.findall(".//w:p", ns):
        parts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = "".join(parts).strip()
        if line:
            lines.append(line)
        else:
            lines.append("")
    return "\n".join(lines)


def _decode_pdf_literal(s: str) -> str:
    s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
    s = s.replace(r"\n", "\n").replace(r"\r", "\r").replace(r"\t", "\t")
    return s


def extract_text_from_pdf(raw_bytes: bytes) -> str:
    """Best-effort pure-Python text extractor for simple selectable-text PDFs."""
    chunks: list[str] = []
    budget=10*1024*1024
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw_bytes, re.DOTALL):
        blob = m.group(1)
        data = None
        try:
            data = zlib.decompressobj().decompress(blob, 2 * 1024 * 1024)
        except Exception:
            data = blob[: 2 * 1024 * 1024]
        budget-=len(data)
        if budget<0:
            raise ValueError("PDF decompressed content too large")
        if b"BT" not in data and b"Tj" not in data and b"TJ" not in data:
            continue
        text = data.decode("latin-1", errors="ignore")
        # Extract literal strings inside Tj / TJ operators
        for tj in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", text):
            val = _decode_pdf_literal(tj).strip()
            if val:
                chunks.append(val)
        for arr in re.findall(r"\[(.*?)\]\s*TJ", text, re.DOTALL):
            parts = [_decode_pdf_literal(p) for p in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)", arr)]
            joined = "".join(parts).strip()
            if joined:
                chunks.append(joined)
        if chunks:
            chunks.append("")
    return "\n".join(chunks).strip()


def extract_text_from_csv(raw_text: str) -> list[dict[str, Any]]:
    """Parse structured CSV question sheets."""
    reader = csv.DictReader(io.StringIO(raw_text.strip()))
    questions: list[dict[str, Any]] = []
    for row in reader:
        norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        title = norm.get("title") or norm.get("question") or norm.get("problem") or ""
        desc = norm.get("description") or norm.get("statement") or title
        if not title and not desc:
            continue
        ptype = "SQL" if "sql" in (norm.get("type") or norm.get("track") or "").lower() else _infer_type(f"{title} {desc}")
        diff_raw = (norm.get("difficulty") or "Medium").capitalize()
        diff = diff_raw if diff_raw in ("Easy", "Medium", "Hard") else _infer_difficulty(f"{title} {desc}")
        pts = _safe_int(norm.get("points") or norm.get("marks"), _default_points(diff))
        inp = norm.get("input") or norm.get("sample_input") or ""
        out = norm.get("output") or norm.get("expected_output") or norm.get("sample_output") or ""
        questions.append({
            "title": (title or desc[:60]).strip()[:120],
            "problem_type": ptype,
            "difficulty": diff,
            "topic": norm.get("topic") or _infer_topic(f"{title} {desc}", ptype),
            "points": pts,
            "description": desc,
            "input_format": norm.get("input_format") or "",
            "output_format": norm.get("output_format") or "",
            "constraints": norm.get("constraints") or "",
            "sql_schema": norm.get("sql_schema") or norm.get("schema") or "",
            "test_cases": [{"input": inp, "expected_output": out, "is_sample": True, "weight": 1}] if out or inp else [],
        })
    return questions


def _safe_int(val: Any, default: int) -> int:
    try:
        m = re.search(r"\d+", str(val))
        return max(1, min(200, int(m.group(0)))) if m else default
    except Exception:
        return default


def _default_points(diff: str) -> int:
    return {"Easy": 20, "Medium": 30, "Hard": 45}.get(diff, 25)


def _infer_type(text: str) -> str:
    low = text.lower()
    sql_hits = sum(
        1 for kw in ("sql", "select ", "create table", "insert into", "group by", "having ", "left join", "inner join", "dense_rank", "where ", "from employees", "from students")
        if kw in low
    )
    return "SQL" if sql_hits >= 2 or "write a sql query" in low or "create table" in low else "DSA"


def _infer_difficulty(text: str) -> str:
    low = text.lower()
    if re.search(r"\b(hard|difficult|expert)\b", low):
        return "Hard"
    if re.search(r"\b(easy|beginner|basic|simple)\b", low):
        return "Easy"
    if re.search(r"\b(medium|moderate|intermediate)\b", low):
        return "Medium"
    if any(k in low for k in ("dynamic programming", "dp", "edit distance", "trapping rain", "window function", "dense_rank")):
        return "Hard"
    if any(k in low for k in ("palindrome", "reverse", "sum of", "factorial", "fibonacci", "count ", "even or odd", "binary search")):
        return "Easy"
    return "Medium"


def _infer_topic(text: str, ptype: str) -> str:
    low = text.lower()
    if ptype == "SQL":
        if "join" in low:
            return "SQL JOINs"
        if "group by" in low or "having" in low:
            return "SQL GROUP BY"
        if "rank" in low or "over(" in low or "over (" in low:
            return "SQL Window Functions"
        if "subquery" in low or "second highest" in low:
            return "SQL Subqueries"
        return "SQL Queries"
    mapping = [
        (("graph", "island", "bfs", "dfs", "shortest path"), "Graphs"),
        (("tree", "bst", "binary tree", "traversal"), "Trees"),
        (("dp", "dynamic programming", "coin change", "knapsack", "subsequence", "edit distance"), "Dynamic Programming"),
        (("stack", "parenthes", "bracket"), "Stack"),
        (("queue", "sliding window", "unique substring"), "Sliding Window"),
        (("binary search", "sorted array"), "Binary Search"),
        (("interval", "merge ", "sort"), "Sorting & Intervals"),
        (("palindrome", "string", "anagram", "vowel", "substring"), "Strings"),
        (("array", "subarray", "matrix", "two sum", "stock", "index"), "Arrays"),
    ]
    for kws, topic in mapping:
        if any(k in low for k in kws):
            return topic
    return "Algorithms"


# Splits on Q1., Q.2), Question 3:, Problem 4., 1., 2) at start of line
_Q_SPLIT_RE = re.compile(
    r"(?im)^(?:\s*(?:Q(?:uestion)?|Problem)\s*\.?\s*(\d+)\s*[:.)\-]|(\d+)\s*[.)]\s+(?=[A-Z]))"
)


def parse_plain_text_paper(raw_text: str) -> list[dict[str, Any]]:
    """Split a raw question paper string into structured question dicts."""
    text = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []

    matches = list(_Q_SPLIT_RE.finditer(text))
    blocks: list[str] = []
    if len(matches) >= 1:
        for idx, m in enumerate(matches):
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            chunk = text[start:end].strip()
            if len(chunk) >= 10:
                blocks.append(chunk)
    else:
        # Fallback: split by horizontal rule or triple blank line
        blocks = [b.strip() for b in re.split(r"\n-{3,}\n|\n={3,}\n|\n{3,}", text) if len(b.strip()) >= 12]

    questions: list[dict[str, Any]] = []
    for i, block in enumerate(blocks):
        lines = [ln.rstrip() for ln in block.split("\n")]
        first_line = lines[0].strip() if lines else f"Question {i + 1}"

        # Extract inline metadata from header/block
        diff_match = re.search(r"[\[(]?\s*(?:difficulty\s*[:\-]\s*)?(easy|medium|hard)\s*[\])]?", first_line, re.I)
        marks_match = re.search(r"(?:marks?|points?|pts)\s*[:\-]?\s*(\d+)|[\[(]\s*(\d+)\s*(?:marks?|pts|points?)\s*[\])]", block, re.I)

        clean_title = re.sub(r"[\[(]\s*(?:easy|medium|hard|\d+\s*(?:marks?|pts|points?)|dsa|sql|python|java)[^\]\)]*[\])]", "", first_line, flags=re.I)
        clean_title = re.sub(r"\s*[:\-–]\s*$", "", clean_title).strip()
        if len(clean_title) > 95:
            clean_title = clean_title[:92].rsplit(" ", 1)[0] + "..."
        if not clean_title:
            clean_title = f"Imported Question {i + 1}"

        # Extract SQL schema (CREATE TABLE ... INSERT INTO ...)
        sql_schema_parts = re.findall(r"((?:CREATE\s+TABLE|INSERT\s+INTO)\b[\s\S]*?;)", block, re.I)
        sql_schema = "\n".join(s.strip() for s in sql_schema_parts)

        # Extract labelled sections
        input_fmt = _extract_section(block, r"Input\s*Format")
        output_fmt = _extract_section(block, r"Output\s*Format")
        constraints = _extract_section(block, r"Constraints")
        sample_in = _extract_section(block, r"(?:Sample\s*)?Input")
        sample_out = _extract_section(block, r"(?:Expected\s*|Sample\s*)?Output")

        ptype = _infer_type(block)
        diff = diff_match.group(1).capitalize() if diff_match else _infer_difficulty(block)
        pts = _safe_int((marks_match.group(1) or marks_match.group(2)) if marks_match else None, _default_points(diff))
        topic = _infer_topic(block, ptype)

        # Clean description (drop duplicated sample/schema sections if long)
        desc = block
        cut = re.search(r"(?im)^\s*(?:Input\s*Format|Output\s*Format|Constraints|Sample\s*Input|Expected\s*Output|Sample\s*Output|Schema)\s*[:\-]", block)
        if cut and cut.start() > 15:
            desc = block[: cut.start()].strip()
        # Drop leading duplicated title line if body has more lines
        desc_lines = [ln for ln in desc.split("\n") if ln.strip()]
        if len(desc_lines) > 1 and desc_lines[0].strip() == first_line:
            desc = "\n".join(desc_lines[1:]).strip()

        test_cases = []
        if sample_in or sample_out:
            test_cases.append({
                "input": ("" if ptype == "SQL" else (sample_in + ("\n" if sample_in and not sample_in.endswith("\n") else ""))),
                "expected_output": sample_out.strip(),
                "is_sample": True,
                "weight": 1,
            })

        questions.append({
            "title": clean_title,
            "problem_type": ptype,
            "difficulty": diff,
            "topic": topic,
            "points": pts,
            "description": desc,
            "input_format": input_fmt,
            "output_format": output_fmt,
            "constraints": constraints,
            "sql_schema": sql_schema,
            "test_cases": test_cases,
        })

    return questions


def _extract_section(block: str, label_regex: str) -> str:
    pat = re.compile(
        rf"(?im)^\s*{label_regex}\s*[:\-]\s*(.*?)(?=^\s*(?:Input\s*Format|Output\s*Format|Constraints|(?:Sample\s*)?Input|(?:Expected\s*|Sample\s*)?Output|Explanation|Schema|CREATE\s+TABLE|Q(?:uestion)?\s*\d+)\s*[:\-]|\Z)",
        re.DOTALL,
    )
    m = pat.search(block)
    if not m:
        return ""
    val = m.group(1).strip()
    return val[:1200]


def parse_uploaded_paper(filename: str, raw_bytes: bytes) -> dict[str, Any]:
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise ValueError("Uploaded file exceeds 5 MB limit.")
    """Unified entry point returning extracted questions and any warnings."""
    ext = (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else "txt"
    warnings: list[str] = []

    if ext == "json":
        data = json.loads(raw_bytes.decode("utf-8", errors="ignore"))
        items = data if isinstance(data, list) else data.get("questions", [])
        questions = []
        for it in items:
            if not isinstance(it, dict):
                continue
            ptype = "SQL" if str(it.get("problem_type") or it.get("type") or "").upper() == "SQL" else "DSA"
            diff = str(it.get("difficulty") or "Medium").capitalize()
            if diff not in ("Easy", "Medium", "Hard"):
                diff = "Medium"
            questions.append({
                "title": str(it.get("title") or "Untitled Question")[:120],
                "problem_type": ptype,
                "difficulty": diff,
                "topic": str(it.get("topic") or _infer_topic(str(it.get("description") or ""), ptype)),
                "points": _safe_int(it.get("points") or it.get("marks"), _default_points(diff)),
                "description": str(it.get("description") or ""),
                "input_format": str(it.get("input_format") or ""),
                "output_format": str(it.get("output_format") or ""),
                "constraints": str(it.get("constraints") or ""),
                "sql_schema": str(it.get("sql_schema") or ""),
                "test_cases": list(it.get("test_cases") or []),
            })
        return {"filename": filename, "char_count": len(raw_bytes), "questions": questions, "warnings": warnings}

    if ext == "csv":
        text = raw_bytes.decode("utf-8-sig", errors="ignore")
        questions = extract_text_from_csv(text)
        return {"filename": filename, "char_count": len(text), "questions": questions, "warnings": warnings}

    if ext == "docx":
        text = extract_text_from_docx(raw_bytes)
    elif ext == "pdf":
        text = extract_text_from_pdf(raw_bytes)
        if len(text.strip()) < 20:
            warnings.append(
                "This PDF appears to be scanned or uses compressed fonts that cannot be parsed automatically. "
                "Please upload a .docx / .txt file, or paste the question paper text in the box below."
            )
    else:
        text = raw_bytes.decode("utf-8-sig", errors="ignore")

    questions = parse_plain_text_paper(text)
    if not questions and not warnings:
        warnings.append("No clearly numbered questions detected. Use labels like 'Q1.', 'Q2.', 'Question 1:' or paste structured text.")
    return {"filename": filename, "char_count": len(text), "questions": questions, "warnings": warnings}
