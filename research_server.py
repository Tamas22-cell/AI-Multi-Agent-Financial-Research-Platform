"""Single-worker research backend. Run with uvicorn research_server:app."""

import hmac
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from reports.run_store import DEFAULT_DB_FILENAME, ResearchRunStore


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "reports" / "output"
DB = OUTPUT / DEFAULT_DB_FILENAME
STORE = ResearchRunStore(DB)


def now():
    return datetime.now(timezone.utc).isoformat()


def set_status(run_id, status, error=None):
    with closing(sqlite3.connect(DB, timeout=10)) as connection, connection:
        connection.execute(
            "UPDATE research_jobs SET status = ?, updated_at = ?, error = ? WHERE run_id = ?",
            (status, now(), error, run_id),
        )


@asynccontextmanager
async def lifespan(app):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=10)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS research_jobs (
                run_id TEXT PRIMARY KEY NOT NULL,
                status TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                error TEXT
            )
        """)
        connection.execute(
            """UPDATE research_jobs SET status = 'failed', updated_at = ?, error = 'Worker restarted'
               WHERE status IN ('queued', 'running')""",
            (now(),),
        )
    with ThreadPoolExecutor(max_workers=1) as app.state.worker:
        yield


app = FastAPI(title="Financial Research API", lifespan=lifespan)
origins = [origin.strip() for origin in os.getenv("RESEARCH_WEB_ORIGINS", "").split(",") if origin.strip()]
if origins:
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
        allow_headers=["Authorization"],
    )


def require_token(authorization: str = Header(default="")):
    token = os.getenv("RESEARCH_API_TOKEN")
    if not token:
        raise HTTPException(status_code=503, detail="Research API access is not configured")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(status_code=401, detail="Valid bearer token required")


def run_research(run_id):
    set_status(run_id, "running")
    try:
        log_dir = OUTPUT / "job_logs"
        log_dir.mkdir(exist_ok=True)
        with (log_dir / f"{run_id}.log").open("wb") as log:
            subprocess.run(
                [sys.executable, "-u", str(ROOT / "main.py")],
                cwd=ROOT, env={**os.environ, "RESEARCH_JOB_ID": run_id},
                stdout=log, stderr=subprocess.STDOUT, timeout=600, check=True,
            )
        if STORE.get(run_id) is None:
            set_status(run_id, "failed", "Run finished without a stored report")
            return
    except subprocess.TimeoutExpired:
        set_status(run_id, "failed", "Research exceeded the 10-minute limit")
        return
    except Exception:
        set_status(run_id, "failed", "Research failed. See the server job log.")
        return
    set_status(run_id, "completed")


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(ROOT / "index.html")


@app.get("/health")
@app.get("/api", include_in_schema=False)
def health():
    return {"status": "ok", "agents": 9}


@app.post("/runs", status_code=202, dependencies=[Depends(require_token)])
def start_run():
    run_id = str(uuid4())
    with closing(sqlite3.connect(DB, timeout=10)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        active = connection.execute(
            "SELECT run_id FROM research_jobs WHERE status IN ('queued', 'running') LIMIT 1"
        ).fetchone()
        if active:
            raise HTTPException(status_code=409, detail={"message": "A run is already active", "run_id": active[0]})
        connection.execute(
            "INSERT INTO research_jobs (run_id, status, updated_at) VALUES (?, 'queued', ?)",
            (run_id, now()),
        )
    try:
        app.state.worker.submit(run_research, run_id)
    except RuntimeError:
        set_status(run_id, "failed", "Worker unavailable")
        raise HTTPException(status_code=503, detail="Worker unavailable") from None
    return {"run_id": run_id, "status": "queued"}


@app.get("/runs/{run_id}", dependencies=[Depends(require_token)])
def run_status(run_id: str):
    with closing(sqlite3.connect(DB, timeout=10)) as connection:
        row = connection.execute(
            "SELECT status, updated_at, error FROM research_jobs WHERE run_id = ?", (run_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"run_id": run_id, "status": row[0], "updated_at": row[1], "error": row[2]}


@app.get("/reports", dependencies=[Depends(require_token)])
def list_reports(limit: int = Query(default=20, ge=1, le=100)):
    return STORE.list_recent(limit)


@app.get("/reports/latest", dependencies=[Depends(require_token)])
def latest_report():
    report = STORE.latest()
    if report is None:
        raise HTTPException(status_code=404, detail="No stored reports")
    return report


@app.get("/reports/{run_id}", dependencies=[Depends(require_token)])
def get_report(run_id: str):
    report = STORE.get(run_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return report
