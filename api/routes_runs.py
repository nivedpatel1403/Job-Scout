"""Pipeline run orchestration (safe mock=True, send=False defaults) + SSE logs + digest send."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .storage import (
    compute_stats,
    get_root,
    load_companies_list,
    load_meta,
    load_yaml_unique,
    read_env_map,
    save_meta,
    serialize_job,
)
from jobhunt.store import Store

router = APIRouter(prefix="/api", tags=["runs"])

_RUNS: dict[str, dict[str, Any]] = {}
_RUNS_LOCK = threading.Lock()


class RunRequestPayload(BaseModel):
    mock: bool = True
    send: bool = False
    internship: bool = False
    refresh: bool = False
    no_draft: bool = False
    limit: int = 10


class SendDigestPayload(BaseModel):
    confirm: bool = False


def _default_run_record(root: Path) -> dict[str, Any]:
    meta = load_meta(root)
    saved = meta.get("last_run")
    if isinstance(saved, dict):
        return saved
    return {
        "id": "run-idle",
        "started_at": "Not run yet",
        "duration_label": "0m 00s",
        "status": "idle",
        "config": {
            "mock": True,
            "send": False,
            "internship": False,
            "refresh": False,
            "no_draft": False,
            "limit": 10,
        },
        "drops": {
            "title_dropped": 0,
            "location_dropped": 0,
            "stale_dropped": 0,
            "passed_prefilter": 0,
        },
        "logs": ["No pipeline runs recorded from UI yet."],
        "warnings": [],
        "matched_job_ids": [],
    }


def _build_cli_args(payload: RunRequestPayload, root: Path) -> list[str]:
    args = [sys.executable, "-m", "jobhunt", "run"]
    if payload.mock:
        args.append("--mock")
        env_map = read_env_map(root / ".env")
        has_any_key = any(
            bool(os.environ.get(k) or env_map.get(k))
            for k in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY")
        )
        if not has_any_key:
            args.extend(["--scorer", "keyword"])
    if payload.send:
        args.append("--send")
    if payload.internship:
        args.append("--internship")
    if payload.refresh:
        args.append("--refresh")
    if payload.no_draft:
        args.append("--no-draft")
    if payload.limit > 0:
        args.extend(["--limit", str(payload.limit)])
    return args


def _execute_run(run_id: str, payload: RunRequestPayload, root: Path) -> None:
    started = time.monotonic()
    cmd = _build_cli_args(payload, root)
    logs: list[str] = []
    warnings: list[str] = []
    exit_code = 1

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            clean = line.rstrip("\r\n")
            if not clean:
                continue
            logs.append(clean)
            if clean.lstrip().startswith("!"):
                warnings.append(clean.strip())
            with _RUNS_LOCK:
                if run_id in _RUNS:
                    _RUNS[run_id]["logs"] = list(logs)
                    _RUNS[run_id]["warnings"] = list(warnings)
        exit_code = proc.wait()
    except Exception as exc:
        logs.append(f"! Run failed to start: {exc}")
        warnings.append(str(exc))

    elapsed = int(time.monotonic() - started)
    duration_label = f"{elapsed // 60}m {elapsed % 60:02d}s"
    status = "completed" if exit_code == 0 else "failed"

    with _RUNS_LOCK:
        record = _RUNS[run_id]
        record["status"] = status
        record["duration_label"] = duration_label
        record["logs"] = logs
        record["warnings"] = warnings
        final_copy = dict(record)

    meta = load_meta(root)
    meta["last_run"] = final_copy
    save_meta(root, meta)


@router.get("/runs/latest")
def get_latest_run(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    with _RUNS_LOCK:
        if _RUNS:
            latest_id = next(reversed(_RUNS))
            return _RUNS[latest_id]
    return _default_run_record(root)


@router.post("/runs")
def start_run(payload: RunRequestPayload, request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    run_id = f"run-{int(time.time() * 1000)}"
    record: dict[str, Any] = {
        "id": run_id,
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "duration_label": "0m 00s",
        "status": "running",
        "config": payload.model_dump(),
        "drops": {
            "title_dropped": 0,
            "location_dropped": 0,
            "stale_dropped": 0,
            "passed_prefilter": 0,
        },
        "logs": [f"Starting jobhunt run (mock={payload.mock}, send={payload.send}, limit={payload.limit})..."],
        "warnings": [],
        "matched_job_ids": [],
    }
    with _RUNS_LOCK:
        _RUNS[run_id] = record

    worker = threading.Thread(
        target=_execute_run,
        args=(run_id, payload, root),
        daemon=True,
    )
    worker.start()
    return record


@router.get("/runs/{run_id}/stream")
def stream_run(run_id: str, request: Request) -> StreamingResponse:
    with _RUNS_LOCK:
        if run_id not in _RUNS:
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")

    def event_gen():
        sent_idx = 0
        while True:
            with _RUNS_LOCK:
                rec = _RUNS.get(run_id)
                if rec is None:
                    break
                logs = rec["logs"]
                status = rec["status"]
            while sent_idx < len(logs):
                chunk = json.dumps({"line": logs[sent_idx], "status": status})
                yield f"data: {chunk}\n\n"
                sent_idx += 1
            if status in {"completed", "failed"}:
                yield f"event: done\ndata: {json.dumps(rec)}\n\n"
                break
            time.sleep(0.25)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.post("/digest/send")
def send_digest(payload: SendDigestPayload, request: Request) -> dict[str, Any]:
    """Send digest only when explicit user confirmation is supplied."""
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation required to send digest.")

    root = get_root(request.app)
    env_map = read_env_map(root / ".env")
    recipient = (os.environ.get("MAIL_TO") or env_map.get("MAIL_TO") or "").strip()
    if not recipient:
        raise HTTPException(status_code=400, detail="MAIL_TO is not configured in .env.")

    digest_path = root / "out" / "digest.html"
    if not digest_path.exists():
        raise HTTPException(status_code=400, detail="out/digest.html does not exist yet. Run the pipeline first.")

    from jobhunt import mailer
    from jobhunt.cli import _load_env

    _load_env(str(root / ".env"))
    doc = digest_path.read_text(encoding="utf-8")
    try:
        mailer.send("Job Scout Digest", doc)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"SMTP delivery failed: {exc}") from exc

    return {"ok": True, "recipient": recipient}
