# ExamHub v3 · Phase 11 implementation checkpoint

28 December 2026 · First remediation batch complete · **NOT READY FOR PRODUCTION**

Use for isolated staging. The previous assessment covers v2. This package contains a modified source copy, the v2 finding register with a v3 addendum, and the following new evidence. No live data was used. The original 57 files were verified against the v2 ZIP.

## Changes and limits

| Finding IDs | Implementation | Remaining work |
|---|---|---|
| EH-002, 007, 008, 011, 024, 049 | Finish commits the locked attempt and grading job together, then returns without calling the judge. Expiry runs independently. Grading workers use five-minute leases, check ownership before saving scores and retry failed evaluations after ten seconds. Run and Submit release database connections during grading. Receipts and final marks have distinct audit events. | A lease may expire during long grading. Duplicate computation remains possible. Each process drains up to 100 jobs serially per cycle. Measure sustained throughput and alert on backlog age. |
| EH-006, 013 | Pending work is excluded from averages, ranks, question statistics and pass rates. Details retain pending rows. The dashboard, history, monitor and CSV avoid false zero marks. | All terminal statuses still count, including cancelled and faculty-terminated attempts. Confirm Q09 before official reporting. Faculty keep all-department access. |
| EH-009, 012, 015, 025 | Retest decisions require a pending request at write time. Archive requires a completed current attempt. Cancelling the prompt stops the request. Stale Stop returns conflict. Failed refreshes show a stale indicator. | Test long monitor sessions, disconnections and multiple faculty on campus equipment. |
| EH-014, 016, 023, 055 | Restored the missing server clock for the IDE and dashboard. The timer rounds up. Edits in the last ten seconds trigger immediate saves. Start can retry. The gate shows the hard stop when scheduled. Two warnings precede the third counted event lock. | The server deadline still applies. A change that has not reached the server can be lost. Final-second traffic needs a realistic simultaneous typing test. |
| EH-017–020, 056–061 | Added connection feedback, reset dialog labels and keyboard handling, narrow-screen wrapping, persistent custom practice input across tabs, device-specific wording, explicit question selection, publication confirmation, duration validation and no-match feedback. Removed the ineffective leaderboard toggle. | Physical devices, assistive technology and the full publication matrix remain unverified. |
| EH-026, 027, 034–036, 038, 039 | Failed login totals are event-specific. Audit totals use the full filter. Fresh databases enforce score ranges and attempt ownership. The importer checks job correspondence and ownership. Expiry and job indexes added. Startup checks for the lease table. | Existing tables do not gain new constraints from CREATE IF NOT EXISTS. Rehearse upgrade and rollback on an isolated copy. |
| EH-047, 052 | Added receipt, retry, stale Stop, duration and competing retest regression checks. Added PostgreSQL and web image build steps to CI. | Workflow YAML parsed locally. Hosted CI and Docker steps have not run here. |

The latest nonempty language draft rule, faculty-only ranking, outage admission and practice clipboard policy remain unchanged. Unlisted findings remain open. See audit/AUDIT_QUESTIONS.md for decisions.

## Executed checks

| Test | Expected | Actual | Status |
|---|---|---|---|
| Disposable SQLite | Regression suite passes | 13 of 13 | PASS |
| Disposable PostgreSQL 16.2 | Same suite passes | 13 of 13 | PASS |
| Two students with controlled scores | Pending work excluded | 16/20 and one rank, then 18/20 and two ranks | PASS |
| Chromium cutoff | Latest acknowledged edit stored | Edit with about 0.255 s remaining saved and visible in the database after expiry | PASS |
| Chromium UI | Recovery and status indicators work | 11 pages checked at 320, 390, 768 and 1440 px. Reset focus, Escape, failed login, retryable Start, retained input, pending grades and stale monitor observed | PASS |
| PostgreSQL pool | Save while 12 grading calls are held | 3.8 ms during the held calls in a focused development run | PASS |
| Fresh schema and migration | Reject inconsistent fixtures and preserve valid rows | Both engines rejected orphan reviews, owner mismatch and excessive marks. Missing-job import rejected. Valid dry run rolled back, import and logical restore matched fixture tables | PASS |
| Finish burst, judge offline | One job and matching draft per attempt | 1,000 HTTP 200 responses, 1,000 distinct attempts and 1,000 matched jobs | PASS |
| Docker grading and recovery of a full queue | Python, Java and SQL grades reconcile | Docker unavailable here | BLOCKED |
| Campus environment, staff identity, backup objectives and real devices | Operational sign-off | No campus infrastructure exercised | NOT TESTED |

The regression suite substitutes the transport with controlled fixtures and advances maintenance explicitly. The live local server runs background maintenance. The final burst used one loopback Uvicorn worker, a 12-connection pool and synthetic accounts. Login concurrency was 8, start and draft concurrency was 48, and 1,000 Finish calls were launched together. Start p95 was 237 ms, draft p95 was 236 ms and Finish p95 was 4.48 s. The burst drained in 5.03 s. All grades remained pending by design. No latency acceptance threshold has been agreed. These measurements cannot certify a campus exam.

## Installation and next checkpoint

1. Extract to a fresh directory. Follow README.md for Python 3.12, configuration, admin creation and the separate judge. Keep the v2 judge image tag. Never share private environment files.
2. For staging, use an empty database and run python manage.py init once. Keep v2 offline during a real cutover and protect a verified backup. For SQLite import, use a consistent backup and an empty initialized PostgreSQL database before creating users or seeding problems. Follow the dry-run instructions in README.md. Never use the SQLite importer for an existing PostgreSQL source.
3. For an existing PostgreSQL installation, restore into isolated staging first. Running init creates missing tables and indexes only. Plan a reviewed constraint migration or fresh schema transfer before deployment. No in-place production migration was executed. Preserve the original database and application together for rollback. Reconcile new writes before switching back.
4. Run python -m unittest discover -s tests -v only with disposable data. Run smoke_judge.py with a real isolated broker. Stop and restart the worker mid-job and reconcile receipts, drafts, jobs, marks and audit records. The recover command processes one bounded cycle. Never discard a queue to clear an alert.
5. Repeat load tests with real judge capacity, staggered and synchronized editing, TLS, campus Wi-Fi, realistic question counts, multiple monitors and measured recovery time. Resolve staff MFA, dependency review, private judge networking, retention, monitoring, latency targets and outage admission before live exams.

## Files changed relative to v2
- .github/workflows/test.yml
- README.md
- TEST_RESULTS.md
- app/__init__.py
- app/db.py
- app/routes/api.py
- app/routes/views.py
- migrate_sqlite_to_pg.py
- static/css/theme.css
- static/js/proctor.js
- templates/auth.html
- templates/dashboard.html
- templates/exam_gate.html
- templates/exam_ide.html
- templates/exam_results.html
- templates/faculty.html
- templates/grading.html
- templates/history.html
- templates/monitor.html
- templates/practice.html
- templates/practice_ide.html
- tests/test_app.py

New files include this checkpoint and the three audit registers under audit/.
