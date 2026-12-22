<p align="center">
  <img src="static/img/avit-logo.png" alt="AvitCseExamHub Logo" height="90" />
</p>

# AvitCseExamHub — College Coding & Proctored Exam Platform

**AvitCseExamHub** is a self-hosted, offline-capable college coding assessment and practice platform built for **Python 3**, **Java (JDK)**, and **SQL (SQLite)** using **Python + Flask + Jinja2 + SQLite (WAL mode)**.

## Key Features
- **Unified Sign-In & Role-Based Portals:** Single login page for **Students**, **Faculty**, and **Master Admin** with two-tier account approvals (**Admin** approves Faculty; **Faculty** approves Students).
- **122+ LeetCode-Style Problems:** `98 DSA` (Python/Java) + `24 SQL` challenges with `class Solution` templates, **Test Result** panels, `Line N` error cards, live stopwatch, `↺ Reattempt`, and **Top 10 Leaderboards** ranked by fastest solve time.
- **Scheduled & Proctored Exams:** Time-windowed exams (`LIVE` / `UPCOMING` / `ENDED`), department/semester targeting, live **Camera & Microphone** monitoring, and **2-warning → lock on 3rd violation** protection.
- **Faculty Console:** Quick Test Builder, **Scheduled Exam Results & Analysis** (score distribution, per-question solve rates, leaderboard, violations), Question Bank CRUD, Question Paper Upload (`.docx`, `.pdf`, `.txt`, `.md`, `.csv`, `.json`), and Retest Approvals.
- **Master Admin Portal:** Faculty approvals, full user/exam oversight, and complete **Login & Audit Logs** with role/action/status filtering, sorting, and **CSV export**.

## Quick Start (Windows PowerShell)
```powershell
pip install -r requirements.txt
python run.py
```

Open `http://localhost:5000` in your browser.
