"""Single-worker research backend. Run with uvicorn research_server:app."""
import hmac
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from reports.run_store import DEFAULT_DB_FILENAME, ResearchRunStore


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "reports" / "output"
STORE = ResearchRunStore(OUTPUT / DEFAULT_DB_FILENAME)


def now():
    return datetime.now(timezone.utc).isoformat()


def set_status(run_id, status, error=None):
    STORE.update_job(run_id, status, now(), error)


@asynccontextmanager
async def lifespan(app):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    STORE.initialize()
    STORE.fail_active_jobs(updated_at=now())
    with ThreadPoolExecutor(max_workers=1) as app.state.worker:
        yield


app = FastAPI(title="Financial Research API", lifespan=lifespan)
origins = [
    origin.strip()
    for origin in os.getenv("RESEARCH_WEB_ORIGINS", "").split(",")
    if origin.strip()
]
if origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization"],
    )


def require_token(authorization: str = Header(default="")):
    token = os.getenv("RESEARCH_API_TOKEN")
    if not token:
        raise HTTPException(
            status_code=503,
            detail="Research API access is not configured",
        )
    if not hmac.compare_digest(
        authorization.encode(),
        f"Bearer {token}".encode(),
    ):
        raise HTTPException(status_code=401, detail="Valid bearer token required")


def run_research(run_id):
    set_status(run_id, "running")
    try:
        log_dir = OUTPUT / "job_logs"
        log_dir.mkdir(exist_ok=True)
        with (log_dir / f"{run_id}.log").open("wb") as log:
            subprocess.run(
                [sys.executable, "-u", str(ROOT / "main.py")],
                cwd=ROOT,
                env={**os.environ, "RESEARCH_JOB_ID": run_id},
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=600,
                check=True,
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


@app.get("/showcase", include_in_schema=False)
def project_showcase():
    return FileResponse(ROOT / "docs" / "showcase.html", media_type="text/html")


@app.get("/dashboard-link-preview.jpg", include_in_schema=False)
def dashboard_link_preview():
    return FileResponse(ROOT / "docs" / "dashboard-link-preview.jpg", media_type="image/jpeg")


@app.get("/health")
@app.get("/api", include_in_schema=False)
def health():
    return {"status": "ok", "agents": 11}


@app.post("/runs", status_code=202, dependencies=[Depends(require_token)])
def start_run():
    run_id = str(uuid4())
    active_id = STORE.create_job_if_idle(run_id=run_id, updated_at=now())
    if active_id:
        raise HTTPException(
            status_code=409,
            detail={"message": "A run is already active", "run_id": active_id},
        )
    try:
        app.state.worker.submit(run_research, run_id)
    except RuntimeError:
        set_status(run_id, "failed", "Worker unavailable")
        raise HTTPException(status_code=503, detail="Worker unavailable") from None
    return {"run_id": run_id, "status": "queued"}


@app.get("/runs/{run_id}", dependencies=[Depends(require_token)])
def run_status(run_id: str):
    status = STORE.get_job(run_id)
    if status is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return status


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
