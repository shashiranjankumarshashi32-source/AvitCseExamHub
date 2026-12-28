"""Run only on disposable data. TEST_DATABASE_URL must identify an empty test database."""

import os, tempfile, unittest, secrets, io, zipfile
from unittest.mock import patch
from pathlib import Path
from contextlib import ExitStack
from fastapi.testclient import TestClient

_scratch = tempfile.TemporaryDirectory()
os.environ.update(
    EXAMHUB_ENV="test",
    EXAMHUB_SQLITE=str(Path(_scratch.name) / "test.sqlite"),
    DATABASE_URL=os.getenv("TEST_DATABASE_URL", ""),
    SMTP_HOST="",
    SMTP_USER="",
    SMTP_PASS="",
    PUBLIC_ORIGIN="",
    JUDGE_TOKEN="",
    SESSION_COOKIE_SECURE="false",
    CAMPUSRANK_SECRET=secrets.token_hex(32),
)
if os.environ["DATABASE_URL"] and not os.environ["DATABASE_URL"].endswith(
    "/examhub_test"
):
    raise RuntimeError("Expected a disposable examhub_test database")
from app import create_app, runner
from app.db import init_db, get_db, close_db, now_iso
from app.auth import hash_password
from app.seed import seed_database
from app.compat import templates
from app.routes.api import sweep
from app.judge import JudgeUnavailable


def fixed_grader(payload, timeout=100):
    # Tests run only these known constants. The application never uses a local fallback.
    if payload["operation"] == "schema":
        return []
    args = payload["args"]
    if args[1] not in ("print(input())", "print(0)", "select 7 as n"):
        raise AssertionError("Unexpected test fixture")
    return runner.execute_against_cases(*args)


class ExamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = ExitStack()
        cls.addClassCleanup(cls.stack.close)
        init_db()
        db = get_db()
        if db.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            raise RuntimeError("Tests require an empty disposable database")
        cls.pw = secrets.token_urlsafe(14)
        for role in ("student", "faculty", "admin"):
            db.execute(
                "INSERT INTO users(id,name,email,password_hash,role,created_at) VALUES(?,?,?,?,?,?)",
                (
                    role,
                    role,
                    role + "@example.test",
                    hash_password(cls.pw),
                    role.upper(),
                    now_iso(),
                ),
            )
        db.commit()
        seed_database()
        close_db()
        # Keep recovery deterministic. Each test advances the worker explicitly.
        cls.stack.enter_context(patch("app._recover", return_value=None))
        cls.app = create_app()
        cls.g = cls.stack.enter_context(TestClient(cls.app))
        for role in ("student", "faculty", "admin"):
            c = TestClient(cls.app)
            cls.stack.callback(c.close)
            r = c.post(
                "/api/auth/login",
                json=dict(email=role + "@example.test", password=cls.pw),
            )
            if r.status_code != 200:
                raise AssertionError(r.text)
            setattr(cls, role, c)
        cls.stack.enter_context(patch("app.judge._post", side_effect=fixed_grader))

    def tearDown(self):
        close_db()

    def check(self, r, expected=200):
        self.assertEqual(r.status_code, expected, r.text[:250])
        return r

    def echo(self, visible=True):
        return dict(
            title="Echo",
            points=10,
            is_practice_visible=visible,
            test_cases=[
                dict(input="3", expected_output="3", is_sample=True),
                dict(input="7", expected_output="7"),
            ],
        )

    def setup_exam(self):
        p = self.check(
            self.faculty.post("/api/faculty/problems", json=self.echo()), 201
        ).json()["id"]
        e = self.check(
            self.faculty.post(
                "/api/faculty/exams/quick-build", json={"problem_ids": [p]}
            ),
            201,
        ).json()["exam_id"]
        start = "/api/exams/" + e + "/start"
        a = self.check(self.student.post(start), 201).json()["attempt_id"]
        self.assertTrue(self.check(self.student.post(start)).json()["resumed"])
        return p, e, a

    def test_templates(self):
        for t in templates.env.list_templates():
            templates.get_template(t)
        for path in ["/auth", "/admin/login"]:
            self.check(self.g.get(path))
        for path in ["/dashboard", "/history", "/practice", "/practice/prob_two_sum"]:
            self.check(self.student.get(path))
        self.check(self.faculty.get("/faculty"))
        self.check(self.admin.get("/admin"))

    def test_origins_and_roles(self):
        self.check(self.g.get("/api/admin/pending-summary"), 401)
        self.check(self.student.get("/api/admin/pending-summary"), 403)
        self.check(
            self.g.post(
                "/api/auth/login", headers={"Origin": "https://invalid.example"}
            ),
            403,
        )
        self.check(self.g.post("/api/auth/login", json=[]), 422)
        self.check(
            self.g.post(
                "/api/auth/login",
                json={"email": "unknown@example.test", "password": "wrong"},
            ),
            401,
        )
        self.check(self.admin.get("/api/admin/audit-logs?limit=ten"), 422)
        self.assertIn("FastAPI", self.g.get("/api/health").json()["stack"])

    def test_signup_approval_reset(self):
        data = dict(
            name="Test Student",
            email="signup@example.test",
            reg_no="R001",
            mobile="0000000000",
            password=self.pw,
            confirm_password=self.pw,
        )
        url = "/api/auth/register-student"
        self.check(self.g.post(url, json={}), 400)
        self.check(self.g.post(url, json=dict(data, name="a" * 10000)), 422)
        self.check(self.g.post(url, json=data), 201)
        self.check(self.g.post(url, json=data), 409)
        self.check(self.g.post(url, json=dict(data, email="other@example.test")), 409)
        c = TestClient(self.app)
        self.addCleanup(c.close)
        self.check(c.post("/api/auth/login", json=data), 403)
        uid = (
            get_db().execute("SELECT id FROM users WHERE roll_no='R001'").fetchone()[0]
        )
        close_db()
        self.check(
            self.faculty.post("/api/faculty/student-approvals/" + uid + "/approve")
        )
        self.check(c.post("/api/auth/login", json=data))
        with patch("app.routes.api.send_password_reset_otp") as mail:
            self.check(
                self.g.post("/api/auth/forgot-password", json={"email": data["email"]})
            )
            otp = mail.call_args.args[-1]
        new = secrets.token_urlsafe(16)
        payload = dict(
            email=data["email"], otp=otp, new_password=new, confirm_password=new
        )
        self.check(self.g.post("/api/auth/reset-password", json=payload))
        self.check(self.g.post("/api/auth/reset-password", json=payload), 400)
        self.check(c.get("/dashboard", follow_redirects=False), 302)

    def test_papers(self):
        url = "/api/faculty/paper/parse"
        self.assertTrue(
            self.check(
                self.faculty.post(url, json={"text": "Q1. Add two integers."})
            ).json()["questions"]
        )
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Q1. Add two integers.</w:t></w:r></w:p></w:body></w:document>',
            )
        for name, buf in [
            ("p.txt", b"Q1. Echo the input."),
            ("p.docx", b.getvalue()),
            ("p.json", b'[{"title":"Echo"}]'),
            ("p.md", b"Q1. Add two numbers."),
        ]:
            self.assertTrue(
                self.check(self.faculty.post(url, files={"file": (name, buf)})).json()[
                    "questions"
                ]
            )
        for name, buf in [("p.xyz", b"abc"), ("p.txt", b"")]:
            self.check(self.faculty.post(url, files={"file": (name, buf)}), 400)
        url = "/api/faculty/paper/import"
        self.check(
            self.faculty.post(url, json={"questions": [{"title": "No tests"}]}), 422
        )
        pid = self.check(
            self.faculty.post(url, json={"questions": [self.echo()]}), 201
        ).json()["problems"][0]["id"]
        self.check(self.student.post("/api/practice/" + pid + "/run", json={}), 404)

    def test_timed_practice(self):
        pid = self.check(
            self.faculty.post("/api/faculty/problems", json=self.echo()), 201
        ).json()["id"]
        path = "/api/practice/" + pid
        for code, taken, score in [
            ("print(0)", 1, 0),
            ("print(input())", 8, 10),
            ("print(input())", 20, 10),
        ]:
            s = self.check(
                self.student.post(
                    path + "/submit",
                    json=dict(code=code, language="python", time_taken_sec=taken),
                )
            ).json()["submission"]
            self.assertEqual(s["score"], score)
        self.assertEqual(
            self.student.get(path + "/leaderboard").json()["my_rank"]["time_taken_sec"],
            8,
        )
        self.assertIn("00:00:08", self.check(self.student.get("/practice")).text)
        self.check(self.admin.get("/api/admin/users/student/details"))
        result = runner.execute_against_cases(
            "sql",
            "select 7 as n",
            [dict(input="", expected_output="n\n7", is_sample=1, weight=1)],
        )
        self.assertEqual(result["overallStatus"], "ACCEPTED")

    def test_retest_and_downloads(self):
        p, e, a = self.setup_exam()
        base = "/api/attempts/" + a
        payload = dict(problem_id=p, language="python", code="print(input())")
        self.check(self.student.get("/attempt/" + a))
        self.check(self.student.put(base + "/draft", json=payload))
        self.check(self.student.post(base + "/heartbeat"))
        self.check(self.student.post(base + "/submit-code", json=payload))
        with patch("app.routes.api.execute_against_cases") as runner:
            for _ in range(2):
                self.assertEqual(self.check(self.student.post(base + "/finish")).json()["attempt"]["status"], "GRADING")
            runner.assert_not_called()
        sweep()
        for i in range(2):
            self.assertEqual(
                self.check(self.student.post(base + "/finish")).json()["attempt"][
                    "total_score"
                ],
                10,
            )
        self.check(self.student.put(base + "/draft", json=payload), 403)
        self.check(self.faculty.get("/faculty/exams/" + e + "/results"))
        self.check(self.faculty.get("/faculty/monitor/" + e))
        for who, path in [
            (self.faculty, "faculty/exams/" + e + "/export-csv"),
            (self.faculty, "faculty/paper/template"),
            (self.admin, "admin/users/export-csv"),
            (self.admin, "admin/audit-logs/export-csv"),
        ]:
            d = self.check(who.get("/api/" + path))
            self.assertIn("attachment", d.headers["content-disposition"])
            self.assertTrue(d.content)
        req = self.check(
            self.student.post(
                base + "/request-retest", json=dict(reason="Approved test")
            ),
            201,
        ).json()["id"]
        self.check(self.faculty.post("/api/faculty/retests/" + req + "/approve"))
        self.assertIn(
            "print(input())", self.check(self.faculty.get("/attempt/" + a)).text
        )
        self.check(self.faculty.delete("/api/faculty/exams/" + e), 409)
        second = self.check(
            self.student.post("/api/exams/" + e + "/start"), 201
        ).json()["attempt_id"]
        self.assertNotEqual(second, a)
        for table, count in [
            ("submissions", 1),
            ("code_drafts", 1),
            ("proctor_events", 2),
        ]:
            self.assertEqual(
                get_db()
                .execute(f"SELECT COUNT(*) FROM {table} WHERE attempt_id=?", (a,))
                .fetchone()[0],
                count,
            )
        self.assertEqual(
            get_db()
            .execute("SELECT attempt_number FROM attempts WHERE id=?", (second,))
            .fetchone()[0],
            2,
        )

    def test_receipt_retry_and_stale_stop(self):
        p, e, a = self.setup_exam()
        base = "/api/attempts/" + a
        self.check(self.student.put(base + "/draft", json=dict(
            problem_id=p, language="python", code="print(input())")))
        with patch("app.routes.api.execute_against_cases", side_effect=JudgeUnavailable()) as runner:
            self.assertEqual(self.check(self.student.post(base + "/finish")).json()["attempt"]["status"], "GRADING")
            runner.assert_not_called()
            self.assertIn(a, self.check(self.student.get("/attempt/" + a)).text)
            page = self.check(self.faculty.get("/faculty/exams/" + e + "/results")).text
            self.assertIn("Provisional results", page)
            self.assertIn("0 completed", page)
            self.assertNotIn("Average Score", page)
            with self.assertLogs(level="ERROR"):
                sweep()
            sweep()
            runner.assert_called_once()
        self.check(self.faculty.post("/api/faculty/exams/" + e + "/attempts/" + a + "/terminate"), 409)
        db = get_db()
        db.execute("UPDATE grading_claims SET lease_until=? WHERE attempt_id=?", ("2000-01-01T00:00:00Z", a))
        db.commit()
        close_db()
        sweep()
        sweep()
        row = get_db().execute("SELECT status,total_score FROM attempts WHERE id=?", (a,)).fetchone()
        self.assertEqual((row[0], row[1]), ("SUBMITTED", 10))
        self.assertEqual(get_db().execute("SELECT COUNT(*) FROM submissions WHERE attempt_id=?", (a,)).fetchone()[0], 1)

    def test_duration_validation(self):
        for value in [0, 9, 241, 10.5, "abc"]:
            self.check(self.faculty.post("/api/faculty/exams/quick-build",
                json={"problem_ids":["prob_two_sum"],"duration_minutes":value}), 422)

    def test_competing_retest_decisions(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        _, e, a = self.setup_exam()
        base = "/api/attempts/" + a
        self.check(self.student.post(base + "/finish"))
        sweep()
        req = self.check(self.student.post(base + "/request-retest",
            json={"reason":"Review this exam"}), 201).json()["id"]
        barrier = Barrier(2)
        def decide(action):
            barrier.wait(timeout=5)
            return self.faculty.post("/api/faculty/retests/" + req + "/" + action).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(decide, ("approve", "reject")))
        self.assertEqual(codes.count(200), 1)
        self.assertIn(max(codes), (404, 409))
        row = get_db().execute("""SELECT r.status,a.archived FROM attempts a
            JOIN retest_requests r ON a.id=r.attempt_id WHERE r.id=?""",(req,)).fetchone()
        self.assertEqual((row[0],row[1]), ("APPROVED",1) if codes[0]==200 else ("REJECTED",0))

    def test_recovery(self):
        p, e, a = self.setup_exam()
        base = "/api/attempts/" + a
        self.check(
            self.student.put(
                base + "/draft",
                json=dict(problem_id=p, language="python", code="print(input())"),
            )
        )
        with patch(
            "app.routes.api.execute_against_cases", side_effect=JudgeUnavailable()
        ):
            self.assertEqual(
                self.check(self.student.post(base + "/finish")).json()["attempt"][
                    "status"
                ],
                "GRADING",
            )
        sweep()
        self.assertEqual(
            get_db()
            .execute("SELECT total_score FROM attempts WHERE id=?", (a,))
            .fetchone()[0],
            10,
        )

    def test_three_strikes(self):
        import time

        p, e, a = self.setup_exam()
        for n in (1, 2, 3):
            if n > 1:
                time.sleep(1.6)
            r = self.check(
                self.student.post(
                    "/api/attempts/" + a + "/violation", json={"type": "TAB_SWITCH"}
                )
            ).json()
            self.assertEqual((r["violation_count"], r["locked"]), (n, n == 3))
            self.assertEqual(r["remaining_warnings"], max(0, 2 - n))
        sweep()
        self.assertEqual(
            get_db()
            .execute("SELECT status FROM attempts WHERE id=?", (a,))
            .fetchone()[0],
            "CANCELLED_VIOLATION",
        )

    def test_expiry_and_schedule(self):
        p, e, a = self.setup_exam()
        url = "/api/faculty/exams/quick-build"
        self.check(
            self.faculty.post(
                url, json={"problem_ids": [p], "duration_minutes": "ten"}
            ),
            422,
        )
        self.check(
            self.faculty.post(
                url,
                json={
                    "problem_ids": [p],
                    "start_at": "2032-02-01T11:00",
                    "end_at": "2032-02-01T10:00",
                },
            ),
            422,
        )
        later = self.check(
            self.faculty.post(
                url, json={"problem_ids": [p], "start_at": "2090-02-01T11:00"}
            ),
            201,
        ).json()["exam_id"]
        self.check(self.student.post("/api/exams/" + later + "/start"), 400)
        self.assertTrue(
            get_db()
            .execute("SELECT start_at FROM exams WHERE id=?", (later,))
            .fetchone()[0]
            .startswith("2090-02-01T05:30")
        )
        get_db().execute(
            "UPDATE attempts SET expires_at=? WHERE id=?", ("2020-01-01T00:00:00Z", a)
        )
        get_db().commit()
        sweep()
        self.assertEqual(
            get_db()
            .execute("SELECT status FROM attempts WHERE id=?", (a,))
            .fetchone()[0],
            "AUTO_SUBMITTED_TIME",
        )

    def test_faculty_and_logout(self):
        d = dict(
            name="Faculty Test",
            faculty_id="F2",
            email="otherfaculty@example.test",
            mobile="0000000000",
            password=self.pw,
            confirm_password=self.pw,
        )
        self.check(self.g.post("/api/auth/register-faculty", json=d), 201)
        uid = get_db().execute("SELECT id FROM users WHERE roll_no='F2'").fetchone()[0]
        close_db()
        self.check(self.admin.post("/api/admin/approvals/faculty/" + uid + "/approve"))
        with ExitStack() as stack:
            c = TestClient(self.app)
            stack.callback(c.close)
            self.check(c.post("/api/auth/login", json=d))
            self.check(c.post("/api/auth/logout"))
            self.assertEqual(
                get_db()
                .execute(
                    "SELECT COUNT(*) FROM audit_logs WHERE event_type='LOGOUT' AND user_id=?",
                    (uid,),
                )
                .fetchone()[0],
                1,
            )
