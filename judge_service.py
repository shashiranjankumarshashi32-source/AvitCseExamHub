"""Run on a dedicated grading machine with rootless Docker. No application credentials required."""

import hmac
import json
import os
import secrets
import subprocess
import threading
from fastapi import FastAPI, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from dotenv import load_dotenv

load_dotenv(".judge.env")
TOKEN = os.getenv("JUDGE_TOKEN", "")
if len(TOKEN) < 32:
    raise RuntimeError("Generate a private JUDGE_TOKEN first")
IMAGE = "examhub-judge:v2"
slots = threading.BoundedSemaphore(int(os.getenv("JUDGE_SLOTS", "3")))
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def execute(job):
    if job.get("operation") == "ready":
        try:
            subprocess.run(
                ["docker", "image", "inspect", IMAGE],
                timeout=3,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            return {"ok": True}
        except (OSError, subprocess.SubprocessError):
            return {"ok": False}
    if job.get("operation") not in {"schema", "grade"}:
        raise HTTPException(422)
    if not slots.acquire(timeout=4):
        raise HTTPException(503, "Judge busy")
    name = "examhub-" + secrets.token_hex(12)
    try:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--pull=never",
            "--name",
            name,
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--read-only",
            "--user=65534:65534",
            "--pids-limit=96",
            "--cpus=1",
            "--memory=512m",
            "--memory-swap=512m",
            "--ulimit",
            "fsize=4194304:4194304",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777",
            "--log-driver=none",
            "-i",
            IMAGE,
        ]
        result = subprocess.run(
            cmd,
            input=json.dumps(job).encode(),
            timeout=85,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return json.loads(result.stdout)
    except (ValueError, OSError, subprocess.SubprocessError):
        try:
            subprocess.run(
                ["docker", "rm", "-f", name],
                timeout=5,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        raise HTTPException(503, "Isolated job failed")
    finally:
        slots.release()


@app.post("/grade")
async def grade(request: Request, authorization: str = Header("")):
    if not hmac.compare_digest(authorization.encode(), ("Bearer " + TOKEN).encode()):
        raise HTTPException(403)
    raw = bytearray()
    async for block in request.stream():
        if len(raw) + len(block) > 8 * 1024 * 1024:
            raise HTTPException(413)
        raw.extend(block)
    return await run_in_threadpool(execute, json.loads(raw))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8791)
