"""Live integration test. This requires the real, isolated judge service."""

from dotenv import load_dotenv

load_dotenv()
from app.judge import execute_against_cases, ready

if not ready():
    raise SystemExit("Judge not ready. Check Docker image and local service.")
for lang, code, want in [
    ("python", "print(7)", "7"),
    (
        "java",
        "class Main { public static void main(String[] a){ System.out.println(7); } }",
        "7",
    ),
    ("sql", "select 7 as n", "n\n7"),
]:
    r = execute_against_cases(
        lang,
        code,
        [{"input": "", "expected_output": want, "is_sample": 1, "weight": 1}],
        4000,
        10,
        "",
    )
    print(lang, r["overallStatus"])
    if r["overallStatus"] != "ACCEPTED":
        raise SystemExit("Judge verification failed")
