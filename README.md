# AVITCSE ExamHub v3

Read PHASE_11.md before upgrading. Use a new database for the full v3 constraints. The judge image retains its existing v2 tag because its protocol and code are unchanged.

Revised source for local evaluation and staging. Read PHASE_11.md and TEST_RESULTS.md before scheduling any graded examination. This package contains no live database, existing passwords, environment files with secrets or pre-created accounts.

## Windows quick start

1. Extract this folder to a new writable location, for example D:\downloads\ExamHub. Keep the old installation and its database separate. Install Python 3.12 with the Windows py launcher. For grading, install Docker Desktop and start it in Linux containers mode. Initial setup requires internet access.
2. Double-click setup_windows.bat once. The script creates .venv, installs dependencies, generates two private configuration files, initializes SQLite, inserts 122 practice problems and asks for your administrator email and password. Enter 12–128 characters twice. Password typing is hidden. There is no default login.
3. Double-click start_windows.bat. Keep both terminals open. The first run builds the grading image and tests all three languages. If Docker is unavailable you can preview the portal without grading. Never run an exam in preview mode.
4. Open http://127.0.0.1:5000/admin/login for administration. Students and faculty use http://127.0.0.1:5000/auth. Use the address shown, consistently. Sign up a faculty member, approve them as administrator, then sign up a student and approve them as faculty. Separate browser profiles keep roles apart.
5. To stop, press Ctrl+C in both terminals. Later launches only need start_windows.bat. Rebuild the grading image after changing the grading code.

Do not share .env, .judge.env, data/, backups or private logs. Rotate any real credentials included in previous project copies. Setup intentionally creates a new installation. Do not copy the old .env into this folder.

## VS Code terminal alternative

Run in the extracted folder using PowerShell. No activation is required.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py configure
.\.venv\Scripts\python.exe manage.py init
.\.venv\Scripts\python.exe manage.py bank
.\.venv\Scripts\python.exe manage.py admin
docker build -f judge/Dockerfile -t examhub-judge:v2 .
.\.venv\Scripts\python.exe judge_service.py
~~~

In a second terminal run the following.

~~~powershell
.\.venv\Scripts\python.exe smoke_judge.py
.\.venv\Scripts\python.exe run.py
~~~

On Linux use python3.12 -m venv .venv and substitute .venv/bin/python for the Windows interpreter path. The smoke test must print ACCEPTED for Python, Java and SQL. If a command fails, correct that step before continuing. Existing admin and environment files are protected against replacement. The bank command only adds missing curated records. For a blank question bank omit that step.

## Exam workflow

- All faculty can manage all departments. A student must match the selected department and semester. Student mobile exam starts are blocked by user-agent checks.
- New questions and imported papers are exam-only unless faculty explicitly publish them to practice. Curated questions are public practice content. Create new private problems for confidential tests. Supply expected output for each case. SQL expected output includes a header and rows separated by newlines, with columns separated by a vertical bar.
- Selectable-text PDF parsing is best effort. Verify every extracted question and test manually. Scanned PDFs need conversion first. Refer to the faculty template for structured input.
- Times entered without offsets use IST. Schedule end is a hard stop, including for late entrants. An open exam freezes referenced questions. Make a new version by creating a new problem. Exams containing attempt records cannot be deleted through the portal.
- New proctored exams warn twice and lock on the third counted event. Near-simultaneous signals within 1.5 seconds are combined. The count includes focus loss and other configured violations. Browser events are advisory and require human review before penalties.
- Autosave queues each question and language. Wait for Saved before leaving. Unacknowledged edits are memory-only and can be lost on browser termination. If grading is offline, Run and Submit report an error. Finalization locks work, records a persistent job and retries pending grading. Check the judge service, then run python manage.py recover if needed. Do not publish results while any attempt is GRADING.
- A retest archives the original attempt and permits a new numbered attempt. The monitor history link opens the original evidence. Legacy evidence already deleted before migration cannot be reconstructed.
- Practice rank uses the fastest accepted practice-only entry. The elapsed time still originates in the browser and must not determine high-stakes awards.

## Deployment boundaries

The web service and grading broker are separate processes. The local launcher binds both to loopback. The web app never falls back to running submitted programs on the host. The broker runs one disposable Docker container per job with no network, no host mounts, a read-only root filesystem, limited temporary space and resource limits. Each job may contain multiple cases. Containers share a host kernel. This is a staging design, not a security certification.

For a campus deployment use a separate, restricted grading host with rootless Docker and a private authenticated TLS proxy to the broker. Put only judge_service.py, its dependencies and its own .judge.env on the broker after building the judge image. Never give it the application DSN or signing key. Do not mount the Docker socket into the web container. The broker reads JUDGE_TOKEN and optional JUDGE_SLOTS (default 3). Keep the token identical in the web service and broker. Use an HTTPS JUDGE_URL for remote traffic. Require smoke_judge.py to pass from the application network.

Use a fresh PostgreSQL database and inject DATABASE_URL, EXAMHUB_ENV=production, PUBLIC_ORIGIN=https://your-campus-host, CAMPUSRANK_SECRET and the judge variables. Generate independent secrets with at least 32 random bytes each. Set DB_POOL_SIZE according to database limits multiplied across workers (12 connections per process by default). Use a separate initialization account for DDL. Run manage.py init once before startup, then admin and optionally bank for a new database. The web Dockerfile is for production configuration. Example build and service commands follow.

~~~sh
docker build -t examhub-web:v3 .
python -m uvicorn run:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 110
~~~

Use a TLS reverse proxy with a 6 MiB request limit, trusted forwarded headers, long enough grading timeouts and shared authentication throttling. Preserve browser Origin. Use one consistent HTTPS hostname and keep public and private listeners separate. Browser camera and microphone permissions require a secure origin or localhost. Configure SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS and optionally SMTP_FROM for STARTTLS. Without SMTP, email and self-service password recovery are unavailable. The mail thread pool does not guarantee delivery after process failure.

/api/health reports web liveness. /api/ready checks a database query, active administrator and judge image availability. It does not execute code. Track queue age, errors, p95 draft latency, database usage and missed heartbeats. The local throttle is per process. Run a full independent review and mixed-load rehearsals at 100, 500 and 1,000 separate users before any campus rollout.

## Existing records and rollback

Do not point v3 at a legacy database. Keep the original service offline during cutover and make a consistent backup. The legacy ZIP supplied for this revision contained an empty SQLite file. The optional importer reads a complete SQLite backup into an initialized, empty PostgreSQL target. It refuses populated targets. Run before adding an administrator or question bank. Review the source for demo accounts and duplicate IDs first. Reset or remove old demonstration credentials in a controlled staging process. Password reset codes are not migrated.

~~~sh
python manage.py init
python migrate_sqlite_to_pg.py /secure/backup.sqlite
python migrate_sqlite_to_pg.py /secure/backup.sqlite --apply
~~~

The first import runs within a rolled-back transaction. The second commits only after count and score comparisons. The source is never removed. Validate identities, attempt numbers, scores, drafts and history independently. Existing PostgreSQL databases require a separately reviewed migration. Keep the previous installation and backup intact. If cutover fails, stop new starts, reconcile writes and return to the prior compatible application/database pair. Restore backups to a separate target before relying on them.
