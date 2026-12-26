"""Job, tracker, stats, and encrypted CI sync API endpoints."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from jobhunt.store import Store
from jobhunt.sync_crypto import decrypt_bytes

from .storage import (
    VALID_STATUSES,
    compute_stats,
    get_root,
    load_companies_list,
    load_meta,
    load_yaml_unique,
    read_env_map,
    save_meta,
    serialize_job,
)

router = APIRouter(prefix="/api", tags=["jobs"])


class JobPatchPayload(BaseModel):
    status: str | None = None
    notes: str | None = None
    applied: bool | None = None
    applied_on: str | None = None
    draft: dict[str, Any] | None = None


class ManualJobPayload(BaseModel):
    company: str
    title: str
    location: str = ""
    url: str = ""
    status: str = "saved"
    notes: str = ""


def _store_and_threshold(root: Path) -> tuple[Store, float, Path]:
    cfg = load_yaml_unique(root / "config.yaml")
    seen_rel = str(cfg.get("seen_file") or "seen.json")
    csv_rel = str(cfg.get("tracker_csv") or "out/tracker.csv")
    threshold = float(cfg.get("score_threshold", 6.0))
    return Store(root / seen_rel), threshold, root / csv_rel


@router.get("/stats")
def get_stats(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    store, threshold, _ = _store_and_threshold(root)
    jobs = [serialize_job(jid, row, threshold) for jid, row in store.data.items() if isinstance(row, dict)]
    boards = [b for b in load_companies_list(root) if b["enabled"]]
    return compute_stats(root, jobs, len(boards), threshold)


@router.get("/jobs")
def list_jobs(
    request: Request,
    q: str | None = None,
    min_score: float | None = None,
    status: str | None = None,
    eligibility: str | None = None,
) -> list[dict[str, Any]]:
    root = get_root(request.app)
    store, threshold, _ = _store_and_threshold(root)
    items = [serialize_job(jid, row, threshold) for jid, row in store.data.items() if isinstance(row, dict)]

    if q:
        needle = q.strip().lower()
        items = [
            j
            for j in items
            if needle in j["title"].lower()
            or needle in j["company"].lower()
            or needle in j["location"].lower()
            or any(needle in s.lower() for s in j["skills"])
        ]
    if min_score is not None:
        items = [j for j in items if j["score"] >= min_score]
    if status:
        items = [j for j in items if j["status"] == status.lower()]
    if eligibility:
        items = [j for j in items if j["eligibility"] == eligibility.lower()]

    items.sort(key=lambda j: (j["score"], j["first_seen"]), reverse=True)
    return items


@router.get("/jobs/{job_id:path}")
def get_job(job_id: str, request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    store, threshold, _ = _store_and_threshold(root)
    row = store.data.get(job_id)
    if not isinstance(row, dict):
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    return serialize_job(job_id, row, threshold)


@router.patch("/jobs/{job_id:path}")
def update_job(job_id: str, payload: JobPatchPayload, request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    store, threshold, csv_path = _store_and_threshold(root)
    row = store.data.get(job_id)
    if not isinstance(row, dict):
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    if payload.status is not None:
        next_status = payload.status.lower()
        if next_status not in VALID_STATUSES:
            raise HTTPException(status_code=422, detail=f"Invalid status: {payload.status}")
        row["status"] = next_status
        is_applied_stage = next_status in {"applied", "interview", "offer"}
        row["applied"] = payload.applied if payload.applied is not None else is_applied_stage
        if is_applied_stage and not row.get("applied_on"):
            row["applied_on"] = datetime.now(timezone.utc).date().isoformat()
    elif payload.applied is not None:
        row["applied"] = payload.applied
        if payload.applied and row.get("status", "new") == "new":
            row["status"] = "applied"

    if payload.applied_on is not None:
        row["applied_on"] = payload.applied_on
    if payload.notes is not None:
        row["notes"] = payload.notes
    if payload.draft is not None:
        row["draft"] = payload.draft

    store.save()
    store.export_csv(csv_path)
    return serialize_job(job_id, row, threshold)


@router.post("/jobs")
def add_manual_job(payload: ManualJobPayload, request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    store, threshold, csv_path = _store_and_threshold(root)
    status = payload.status.lower()
    if status not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail=f"Invalid status: {payload.status}")

    slug = re.sub(r"[^a-z0-9]+", "-", payload.company.lower()).strip("-") or "company"
    now = datetime.now(timezone.utc)
    job_id = f"manual:{slug}:{int(now.timestamp() * 1000)}"
    is_applied = status in {"applied", "interview", "offer"}
    store.data[job_id] = {
        "ats": "manual",
        "first_seen": now.isoformat(timespec="seconds"),
        "company": payload.company.strip(),
        "title": payload.title.strip(),
        "location": payload.location.strip() or "Not specified",
        "url": payload.url.strip(),
        "score": 7.0,
        "reason": "Manually added to Application Tracker.",
        "assessment": {"eligibility": "eligible", "evidence": []},
        "draft": {},
        "emailed": False,
        "applied": is_applied,
        "applied_on": now.date().isoformat() if is_applied else None,
        "status": status,
        "notes": payload.notes,
    }
    store.save()
    store.export_csv(csv_path)
    return serialize_job(job_id, store.data[job_id], threshold)


@router.get("/tracker/export")
def export_tracker(request: Request) -> Response:
    root = get_root(request.app)
    store, _, csv_path = _store_and_threshold(root)
    out_file = store.export_csv(csv_path)
    content = out_file.read_text(encoding="utf-8")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tracker.csv"'},
    )


def _download_encrypted_ci_store(root: Path) -> tuple[bytes, int]:
    """Use logged-in `gh` CLI to download latest encrypted store-<run> artifact."""
    list_proc = subprocess.run(
        [
            "gh",
            "run",
            "list",
            "--workflow",
            "daily.yml",
            "--status",
            "completed",
            "--limit",
            "10",
            "--json",
            "databaseId,number,conclusion,updatedAt",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=25,
    )
    if list_proc.returncode != 0:
        err = (list_proc.stderr or list_proc.stdout or "gh run list failed").strip()
        raise RuntimeError(f"GitHub CLI error: {err}")

    runs = json.loads(list_proc.stdout or "[]")
    if not isinstance(runs, list) or not runs:
        raise RuntimeError("No completed daily.yml workflow runs found on GitHub.")

    target_run = next((r for r in runs if r.get("conclusion") == "success"), runs[0])
    run_id = str(target_run["databaseId"])
    run_number = int(target_run["number"])

    with tempfile.TemporaryDirectory() as tmp:
        dl_proc = subprocess.run(
            [
                "gh",
                "run",
                "download",
                run_id,
                "-n",
                f"store-{run_number}",
                "-D",
                tmp,
            ],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=45,
        )
        if dl_proc.returncode != 0:
            err = (dl_proc.stderr or dl_proc.stdout or "artifact download failed").strip()
            raise RuntimeError(
                f"Could not download encrypted artifact store-{run_number}: {err}"
            )

        enc_path = Path(tmp) / "seen.json.enc"
        if not enc_path.exists():
            matches = list(Path(tmp).rglob("seen.json.enc"))
            if not matches:
                raise RuntimeError(f"store-{run_number} artifact did not contain seen.json.enc")
            enc_path = matches[0]
        return enc_path.read_bytes(), run_number


@router.post("/sync/ci")
def sync_from_ci(request: Request) -> dict[str, Any]:
    """Download & decrypt CI seen.json.enc using gh login and merge safely."""
    root = get_root(request.app)
    env_map = read_env_map(root / ".env")
    secret = (os.environ.get("SYNC_ENCRYPTION_KEY") or env_map.get("SYNC_ENCRYPTION_KEY") or "").strip()
    if not secret:
        raise HTTPException(
            status_code=400,
            detail="SYNC_ENCRYPTION_KEY is not set in local .env; refusing unencrypted sync.",
        )

    try:
        encrypted_bytes, run_number = _download_encrypted_ci_store(root)
        plaintext = decrypt_bytes(encrypted_bytes, secret)
        remote_data = json.loads(plaintext.decode("utf-8"))
        if not isinstance(remote_data, dict):
            raise ValueError("Decrypted CI store must be a JSON object.")
    except HTTPException:
        raise
    except Exception as exc:
        # Never touch local seen.json on any failure
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    store, _, csv_path = _store_and_threshold(root)
    counts = store.merge_ci(remote_data)
    if counts["added"] > 0 or counts["updated"] > 0:
        store.export_csv(csv_path)

    now_label = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta = load_meta(root)
    meta["last_synced_at"] = now_label
    meta["last_synced_run"] = run_number
    save_meta(root, meta)

    return {
        "ok": True,
        "run_number": run_number,
        "synced_count": counts["added"] + counts["updated"],
        **counts,
        "last_synced_at": now_label,
    }
