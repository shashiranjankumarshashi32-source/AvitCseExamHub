"""AvitCseExamHub entry point (FastAPI + Uvicorn)."""
import os
import uvicorn
from app import create_app
from app.runner import get_available_languages

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    langs = ", ".join(l["label"] for l in get_available_languages() if l["available"])
    print("=" * 56)
    print("  AvitCseExamHub — Coding & Proctored Exam Platform (FastAPI)")
    print(f"  Local URL : http://localhost:{port}")
    print(f"  Languages : {langs}")
    print("  Admin     : avitcse@avit.ac.in / AvitCse@123")
    print("  Faculty   : faculty@college.edu / Admin@123")
    print("  Student   : student@college.edu / Student@123")
    print("=" * 56)
    uvicorn.run(app, host="0.0.0.0", port=port)
