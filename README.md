# CampusRank Py — Python / Flask Coding Exam Platform

A complete **reframed Python architecture** of CampusRank built with **Flask 3 + Jinja2 SSR + SQLite3 (WAL)** and an **Academic Indigo + Emerald** design system (separate from the Node.js SPA version!).

## How This Differs from the Node.js Version
- **Backend:** Python 3.14 + **Flask Blueprints** (`app/routes/views.py` + `app/routes/api.py`) with `app/__init__.py` factory pattern
- **Frontend:** **Server-Side Rendered Jinja2 Templates** (multi-page routes `/dashboard`, `/exam/<id>/gate`, `/attempt/<id>`, `/practice`, `/faculty`, `/faculty/monitor/<id>`) instead of a client-side hash-router SPA
- **Theme:** Clean daylight **Indigo + Emerald** portal paired with a crisp dark coding IDE
- **Port:** Runs on `http://localhost:5000` (so it can even run side-by-side with the Node.js version on `3000`)

## All Included Features
- **Python 3, Java (JDK) & SQL (SQLite)** real code execution with bounded `threading.Semaphore` concurrency queue (~1,000 simultaneous users)
- **18 Curated LeetCode-style Problems** (Easy / Medium / Hard DSA + SQL with live schema tables)
- **Scheduled Exam System** (no access codes; live `Starts in HH:MM:SS` countdowns)
- **Fair 2-Warning Proctoring** (2 warnings for tab switch / fullscreen exit; locked & auto-submitted on 3rd violation)
- **Live Camera & Microphone Access** (pre-exam device check, corner preview, Web Audio mic meter, sustained noise alerts)
- **Auto-Generated Starter Code** (removed manual starter fields from admin question creation)
- **Practice Arena** with **live Stopwatch**, **`↺ Reattempt`**, **Past Submission Code Viewer + Load**, and **Per-Problem Leaderboard**
- **Retest Request & Audit History** (student requests, faculty Approve/Reject, direct/bulk retest, archived attempts)
- **Dedicated Student & Faculty/Staff Registration Pages** (with confirm password validation)
- **Admin Privacy Protection** (anonymized `CAND-XXXXXX` IDs — admin cannot view personal names, emails, mobile numbers, or registration numbers)

## Run in Windows PowerShell
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\campusrank-python
python run.py
```

Open **http://localhost:5000**:
- **Faculty / Admin:** `faculty@college.edu` / `Admin@123`
- **Student:** `student@college.edu` / `Student@123`

For production deployment serving 1,000+ concurrent exam students, run behind **Waitress / Gunicorn** + **Nginx (HTTPS)** and containerize untrusted student code execution.
