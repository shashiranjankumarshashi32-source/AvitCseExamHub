# Historical v2 verification record • 27 December 2026

Local synthetic tests used Python 3.12, SQLite and an isolated PostgreSQL 16.2 instance. The source ZIP was preserved. No previous environment settings or external mail services were used.

| Regression scenario | SQLite | PostgreSQL |
|---|---|---|
| Schedule conversion, invalid duration and expiry sweep | PASS | PASS |
| Faculty registration, approval and audited sign-out | PASS | PASS |
| Origin, guest and student permission checks | PASS | PASS |
| Pasted text, TXT, DOCX, MD, JSON, rejected files and private import | PASS | PASS |
| Grader interruption and recovery of a saved solution | PASS | PASS |
| Submission, repeated finish, four downloads and retained retest evidence | PASS | PASS |
| Student approval, duplicates, reset reuse and session invalidation | PASS | PASS |
| Template compilation and primary page rendering | PASS | PASS |
| Two counted warnings followed by lock on event three | PASS | PASS |
| Timed practice, ranking, admin details and SQL scalar case | PASS | PASS |

Ten unittest methods passed per engine. Tests replace the judge transport with a restricted test fixture that runs only fixed, known examples. The main app has no local grading fallback. The mail sender was mocked for OTP validation. Java Main and Solution examples separately earned 10/10 using the JDK 21 compiler module on the test host.

Chromium navigation checked sign-in at 320, 390, 768 and 1440 CSS pixels. The page width matched the viewport and the password had a linked label. Desktop login, active navigation, practice, history, faculty, monitor, results and administrator pages were opened. A simulated HTTP 500 during autosave produced a retry notice. After restoring the connection the editor displayed Saved. An SQLite-to-PostgreSQL dry run and committed copy were exercised on disposable databases.

## Reproduce

Install requirements-test.txt in a clean Python 3.12 virtual environment and run:

~~~sh
python -m unittest discover -s tests -v
~~~

SQLite uses a temporary file. For PostgreSQL set TEST_DATABASE_URL to a new, disposable database whose URL ends in /examhub_test. The suite writes fixtures and leaves PostgreSQL records for inspection. Use a fresh database for another run. The included CI workflow adds a Docker smoke check. It has not been run by an external CI service.

## Still unverified

- Docker build and broker-to-container execution, Windows batch launch, real SMTP and physical camera/microphone/fullscreen behavior.
- Production TLS, admission limits, cross-worker recovery under failure, backup restoration, security isolation and concurrent exam capacity.
- Full PDF and CSV import accuracy, real identity data, all hidden question outcomes and migrations from installations with custom schema changes.

The revised application is a candidate for staging. Passing these checks does not establish readiness for 500–1,000 simultaneous exams.
