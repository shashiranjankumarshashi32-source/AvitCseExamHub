# Audit progress and restart checkpoint

28 December 2026 · Phase 10 · Confirmed baseline `AVITCSE_ExamHub_v2.zip`  
SHA-256 `04682892a6e09da38e84a52b88de2bcdf741409713d959d53b2c186bf4bcd8d0`

**Checkpoint P10 • Phases 0–10 complete • 11 of 11 phases • 100%**

Progress measures phase count, rounded to the nearest percent. It is not a readiness score or an estimate of effort. Audit complete. No audit phases pending. Remediation remains open.

| Phase | Status | Deliverable |
|---|---|---|
| 0 Discovery | Complete | Project_Inventory.md |
| 1 Architecture | Complete | Architecture_Audit.md |
| 2 Frontend | Complete | Frontend_Audit.md |
| 3 Backend and API | Complete | Backend_API_Audit.md |
| 4 Database | Complete | Database_Audit.md |
| 5 Security | Complete | Security_Audit.md |
| 6 QA | Complete | QA_Test_Report.md |
| 7 Performance | Complete | Performance_Audit.md |
| 8 Deployment | Complete | Deployment_Audit.md |
| 9 Product | Complete | Product_Improvement_Plan.md |
| 10 Consolidation | Complete | Production_Readiness_Audit_Report.docx and Critical_Issues_and_Action_Plan.docx |

## Phase 0 • Discovery history

- Verified archive integrity, extracted into an isolated read-only tree and compared all 57 member files with the ZIP. The baseline and earlier upload were left unchanged.
- Reviewed structure and discovery-level declarations in README.md, TEST_RESULTS.md, requirements.txt, requirements-test.txt, .env.example, run.py, manage.py, start_windows.bat, Dockerfile, judge/Dockerfile, judge_service.py, migrate_sqlite_to_pg.py, app/__init__.py, app/auth.py, app/compat.py, app/db.py, app/judge.py, app/mailer.py, app/routes/api.py, app/routes/views.py, tests/test_app.py and .github/workflows/test.yml.
- Other members were inventoried by path and size only. No detailed code review, application execution, security probing, database operation or benchmark was performed. All application tests are NOT TESTED for this audit. Prior results were not counted.
- Recorded EH-001 through EH-005 in AUDIT_FINDINGS.md. Open decisions at that checkpoint were Q01 through Q04 in AUDIT_QUESTIONS.md.

## Phase 1 • Architecture

- Confirmed Q01. The archived ZIP hash matches the Phase 0 record. All 57 extracted files matched the ZIP byte for byte. Source was read-only.
- Entry and identity review covered run.py, app/__init__.py, app/compat.py and app/auth.py. Storage and workflow review covered app/db.py, app/routes/api.py, app/routes/views.py, app/ranking.py and app/mailer.py.
- Grading review covered app/judge.py, judge_service.py, judge/entry.py and app/runner.py. Browser communication was traced only at the relevant calls in templates/exam_ide.html, templates/exam_results.html and static/js/proctor.js. This does not count as a frontend audit.
- Updated EH-001 through EH-005 and added EH-006 through EH-011. Confirmed requirements for immediate receipts and provisional statistics based on completed attempts only. No application or load tests executed. Static file comparison and syntax-tree counts only. No system was changed.
- Deliverables now comprise Project_Inventory.md retained from Phase 0, Architecture_Audit.md and all three tracking documents. Next finding ID EH-012.

## Phase 2 • Frontend

| Review batch | Files inspected under ExamHub/ |
|---|---|
| Navigation, forms and design | templates/base.html, auth.html, admin_login.html, error.html and static/css/theme.css |
| Student state and reporting | templates/dashboard.html, history.html, grading.html, attempt_summary.html |
| Practice and exams | templates/practice.html, practice_ide.html, exam_gate.html, exam_ide.html and static/js/editor.js, proctor.js |
| Staff and live updates | templates/faculty.html, admin.html, exam_results.html, monitor.html |
| Asset sizes and references only | static/img/avit-logo.png, avit-logo-dark.png, avit-logo-dark.jpg, campus-hero.jpg |

- Verified all 57 project files against the original archive after checks. No project source or original data changed.
- Chromium checks with synthetic SQLite fixtures covered theme persistence, draft error and recovery, grading receipt, dashboard, history, analysis, cancelled retest, interrupted sign-in and start, monitor polling, reset accessibility, practice input and 44 screen widths. Three checks passed and nine failed including the grouped width matrix. See Frontend_Audit.md for limits.
- Updated EH-006 and EH-011. Added EH-012 through EH-022 and Q11. Five new high-priority findings include four reproduced bugs and one unverified deadline risk.

## Phase 3 • Backend and API

| Batch | Files inspected and scope |
|---|---|
| Entry and identity | run.py, app/__init__.py, app/auth.py, app/compat.py, app/routes/api.py 1–200 and 414–813. Middleware, parsing, session, registration, reset and health. |
| Attempts and grading | app/routes/api.py 201–413 and 814–1474, app/judge.py, app/ranking.py, selected app/db.py connection and uniqueness definitions. Compared static/js/proctor.js 210–244 and templates/practice_ide.html 128–146, 251–253. |
| Staff and reporting | app/routes/api.py 1475–end, selected app/routes/views.py eligibility, history, faculty and admin queries, app/plagiarism.py, app/paper_parser.py, app/mailer.py and templates/admin.html 17, 278. |

- Verified all six prior checkpoint files and all 57 project members. Matched 50 API registrations to source. No project or original data changes.
- Isolated API checks covered roles, build, start and resume, drafts, delayed receipt, repeat finish, pending export, simulated recovery, proctor lock, audit accuracy, stale stop and retest. Ten grouped checks passed and seven failed. See Backend_API_Audit.md for exact results and exclusions.
- Added EH-023 through EH-033. Confirmed EH-011 with a controlled grader and EH-006 in CSV. No campus-capacity result or real judge test.

## Phase 4 • Database

- Schema and pool review covered app/db.py, app/__init__.py startup and recovery, and app/compat.py transaction cleanup.
- Workflow review covered selected attempt, grading, archive, approval and reporting queries in app/routes/api.py and app/routes/views.py, plus app/ranking.py.
- Migration and recovery review covered migrate_sqlite_to_pg.py, manage.py, README.md and .github/workflows/test.yml.
- Verified the seven-document Phase 3 checkpoint, tracker contents and 57 source files. Isolated SQLite and PostgreSQL 16.2 checks covered constraints, backup, migration, rollback, restore, grading recovery and interleaved review writes. Nine grouped checks passed and five failed. SQLite query plans were inspected separately.
- Reproduced EH-009 at database level. Added EH-034 through EH-040 and Q12. No live data or application changes.

## Phase 5 • Security controls

- Access and identity controls in app/__init__.py, app/auth.py, app/compat.py, selected app/routes/api.py and app/routes/views.py paths, app/mailer.py, manage.py and tests/test_app.py.
- Data handling in app/db.py, app/ranking.py, app/paper_parser.py and sampled rendering in templates/monitor.html, templates/admin.html and templates/exam_ide.html.
- Execution and build controls in app/judge.py, judge_service.py, judge/entry.py, selected app/runner.py paths, Dockerfile, judge/Dockerfile, .gitignore, .dockerignore, requirements.txt, requirements-test.txt, .github/workflows/test.yml and README.md.
- Verified all 57 source files, the prior ZIP and its available Markdown copies. Ran test_origins_and_roles, test_signup_approval_reset, test_faculty_and_logout and test_papers on fresh SQLite and PostgreSQL 16.2 databases. All eight executions passed. Cookie, header, production guard and direct version checks passed. Mail and judge were not exercised live.
- EH-041 through EH-046 added. Release advisory scan and container checks blocked. External controls untested. Track the test-client warning in QA. No project changes.

## Phase 6 • Functional and QA testing

- Test infrastructure first. Inspected tests/test_app.py, requirements-test.txt, smoke_judge.py, TEST_RESULTS.md and .github/workflows/test.yml. Historical results were excluded from the counts.
- Workflow and assertion review covered selected app/routes/api.py and app/routes/views.py paths, app/compat.py, app/runner.py, app/judge.py, judge/entry.py, templates/exam_ide.html, templates/exam_results.html and static/js/proctor.js. Exercised rendered auth, dashboard, history, practice, exam, faculty, monitor and admin screens.
- Verified all nine checkpoint entries and 57 project files. All ten existing tests passed on each engine. Additional helper, runner, API and browser checks recorded 17 passes and 18 failures. See QA_Test_Report.md for status by test. Live Docker judge verification blocked. No original files changed.
- Updated EH-016 and EH-006. Added EH-047. The extra cases are documented in the report and are not part of the shipped suite.

## Phase 7 • Performance and scalability

- Exam workloads and storage. Reviewed app/routes/api.py start, heartbeat, draft, run, monitor, finish and sweep paths, app/db.py pooling and indexes, app/__init__.py recovery, run.py and templates/exam_ide.html.
- Grading and analysis. Reviewed app/judge.py, judge_service.py slot and timeout configuration, app/plagiarism.py pair comparison and templates/monitor.html polling.
- Browser. Measured auth, dashboard, practice and practice_ide templates, static/css/theme.css caching and static/js/editor.js input handling.
- Verified ten checkpoint entries, tracker versions and 57 unchanged project files. Measured 500 and 1,000 sessions on disposable PostgreSQL, paced load, simultaneous saves, monitor sizes, web CPU and RSS, editor work, page loads, similarity and temporary-table selectors. A held-grader test reproduced pool contention. First finish batch disconnected. Fresh run reconciled 1,000 of 1,000 drafts and queued jobs. Actual code grading was disabled.
- Added EH-048 and EH-049. Updated evidence for EH-007, EH-021, EH-028, EH-029 and EH-038. Q14 added. Performance_Audit.md distinguishes estimates and measurements.

## Phase 8 • Deployment

- Packaging and startup. README.md, .env.example variable names, .gitignore, .dockerignore, Dockerfile, judge/Dockerfile, setup_windows.bat, start_windows.bat, run.py, manage.py and requirements manifests.
- Runtime. app/__init__.py, app/db.py pool configuration, app/routes/api.py health, readiness, exam start and recovery paths, app/judge.py, app/mailer.py and judge_service.py.
- Release and rollback. .github/workflows/test.yml, smoke_judge.py, tests/test_app.py probe coverage, migrate_sqlite_to_pg.py and the Phase 4 and Phase 7 records.
- Verified 11 checkpoint entries, current trackers and 57 original project files. Production-mode local HTTPS and PostgreSQL rehearsal with a simulated broker. Tested schema startup, management commands, cookies, health checks, outage, recovery, shutdown and configuration preservation. 14 grouped passes, two launch-criterion failures, one blocked group and two untested groups. See Deployment_Audit.md.
- Added EH-050–054 and Q15. No real deployment, live judge or external mail. No changes to the project.

## Phase 9 • Product and UX

- Student journey. Reviewed templates/dashboard.html, exam_gate.html, exam_ide.html, history.html, attempt_summary.html and practice.html. Compared the displayed time with app/routes/api.py and reviewed retest lookups in app/routes/views.py.
- Staff journey. Reviewed templates/faculty.html, exam_results.html and admin.html, the quick-build and exam-start handlers in app/routes/api.py and the leaderboard setting in app/db.py. Searched template, app and browser script references for show_leaderboard.
- Reused the prior frontend, QA, performance and deployment evidence for confirmed blockers. No new live user study was performed.
- Verified the 12-document checkpoint and all 57 project files. New Chromium checks used synthetic SQLite fixtures. Compared builder defaults, posted and stored duration, camera-only wording, both leaderboard states, zero-result search, administrator approvals and effective expiry for a late start. The late start displayed 45 minutes with approximately 15 available. No production data or code changes.
- Added EH-055 through EH-061 and Q16. Product_Improvement_Plan.md groups improvements into four tiers with owner roles, example wording and future acceptance checks. Those checks are not claimed as completed fixes.

## Phase 10 • Final consolidation

28 December 2026. **NOT READY FOR PRODUCTION.** The equally weighted judgment across ten categories is 52/100. The score does not override release blockers. The 61 findings comprise 35 P1, 23 P2 and 3 P3, with no recorded P0.
 
- Verified all 57 project members against the v2 ZIP. Reviewed the ten phase documents and three tracking files from the verified Phase 9 checkpoint. No application tests were rerun during consolidation.
- Reconciled each ID to one work package. Rendered and inspected five report pages and three action-plan pages. Validated the final archive structure. Source, production data and configuration remain unchanged.
- The final archive includes 13 Markdown records and both Word documents. Earlier phase documents describe their own checkpoints. This tracker supersedes their progress statements.

## Remediation handoff

Use AVITCSE_ExamHub_v2.zip with ExamHub_Final_Audit.zip. Check the hash before comparing a later revision. Begin with deadline, receipt, academic decision and pending-score acceptance tests. Preserve finding IDs and record the build, owner, test evidence and review decision for every fix. Start new issues at EH-062. Carry Q02–Q04 and Q09–Q16 forward. No fix, deployment or live grader approval is implied.

## Archive manifest

Relative paths below are inside ExamHub/. The manifest records file sizes in bytes and does not imply line-by-line inspection.

| Path | Bytes |
|---|---:|
| `.dockerignore` | 160 |
| `.env.example` | 257 |
| `.github/workflows/test.yml` | 575 |
| `.gitignore` | 183 |
| `Dockerfile` | 418 |
| `README.md` | 8815 |
| `TEST_RESULTS.md` | 2936 |
| `app/__init__.py` | 8361 |
| `app/auth.py` | 4043 |
| `app/compat.py` | 8899 |
| `app/db.py` | 18816 |
| `app/judge.py` | 2248 |
| `app/mailer.py` | 5757 |
| `app/paper_parser.py` | 15551 |
| `app/plagiarism.py` | 3676 |
| `app/question_bank_extra.py` | 51211 |
| `app/ranking.py` | 1453 |
| `app/routes/__init__.py` | 27 |
| `app/routes/api.py` | 94791 |
| `app/routes/views.py` | 34060 |
| `app/runner.py` | 21671 |
| `app/seed.py` | 43728 |
| `judge/Dockerfile` | 255 |
| `judge/entry.py` | 408 |
| `judge_service.py` | 3207 |
| `manage.py` | 2697 |
| `migrate_sqlite_to_pg.py` | 3502 |
| `requirements-test.txt` | 34 |
| `requirements.txt` | 191 |
| `run.py` | 175 |
| `setup_windows.bat` | 581 |
| `smoke_judge.py` | 814 |
| `start_windows.bat` | 704 |
| `static/css/theme.css` | 21078 |
| `static/img/avit-logo-dark.jpg` | 74543 |
| `static/img/avit-logo-dark.png` | 219086 |
| `static/img/avit-logo.png` | 353681 |
| `static/img/campus-hero.jpg` | 284837 |
| `static/js/editor.js` | 5361 |
| `static/js/proctor.js` | 12459 |
| `templates/admin.html` | 28586 |
| `templates/admin_login.html` | 3553 |
| `templates/attempt_summary.html` | 4332 |
| `templates/auth.html` | 18876 |
| `templates/base.html` | 9749 |
| `templates/dashboard.html` | 4934 |
| `templates/error.html` | 429 |
| `templates/exam_gate.html` | 7542 |
| `templates/exam_ide.html` | 16242 |
| `templates/exam_results.html` | 9589 |
| `templates/faculty.html` | 35467 |
| `templates/grading.html` | 369 |
| `templates/history.html` | 2503 |
| `templates/monitor.html` | 9319 |
| `templates/practice.html` | 12713 |
| `templates/practice_ide.html` | 17743 |
| `tests/test_app.py` | 15892 |

## P11 · 28 December 2026 · First remediation batch complete

The original read-only audit remains 100% complete. Remediation is partial. Work continued in a separate ExamHub v3 tree. PHASE_11.md records the files changed, decisions, isolated test outcomes, remaining risks and next steps. Resume with an isolated real judge and end-to-end load test, keeping the v2 source and deployment data intact.
