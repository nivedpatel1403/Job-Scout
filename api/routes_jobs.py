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
import requests

from jobhunt import llm
from jobhunt.cli import _load_env, validate_profile
from jobhunt.fetch import ENDPOINTS, Job, UA, fetch_board, hydrate_missing_descriptions, strip_html
from jobhunt.providers import LLMError, resolve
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


class BulkStatusPayload(BaseModel):
    job_ids: list[str]
    status: str


def _apply_status_to_row(
    row: dict[str, Any],
    next_status: str,
    applied_override: bool | None = None,
) -> None:
    normalized = next_status.lower()
    if normalized not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail=f"Invalid status: {next_status}")
    row["status"] = normalized
    is_applied_stage = normalized in {"applied", "interview", "offer"}
    row["applied"] = applied_override if applied_override is not None else is_applied_stage
    if is_applied_stage and not row.get("applied_on"):
        row["applied_on"] = datetime.now(timezone.utc).date().isoformat()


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


@router.post("/jobs/bulk-status")
def bulk_update_job_status(payload: BulkStatusPayload, request: Request) -> dict[str, Any]:
    """Update status for many seen.json records atomically while preserving CI dedupe."""
    root = get_root(request.app)
    store, _, csv_path = _store_and_threshold(root)
    next_status = payload.status.lower()
    if next_status not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail=f"Invalid status: {payload.status}")

    updated = 0
    for jid in payload.job_ids:
        row = store.data.get(jid)
        if isinstance(row, dict):
            _apply_status_to_row(row, next_status)
            updated += 1

    if updated > 0:
        store.save()
        store.export_csv(csv_path)

    return {"ok": True, "updated_count": updated, "status": next_status}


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
        _apply_status_to_row(row, payload.status, payload.applied)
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


def _hydrate_single_job_description(job: Job) -> str:
    """Best-effort fetch of live JD text for a stored seen.json job."""
    parts = job.job_id.split(":", 2)
    if len(parts) == 3 and parts[0] in ENDPOINTS and parts[1]:
        try:
            board_jobs = fetch_board(parts[0], parts[1], job.company)
            for fetched in board_jobs:
                if fetched.job_id == job.job_id or (fetched.url and fetched.url == job.url):
                    if fetched.description:
                        job.description = fetched.description
                    if fetched.salary and not job.salary:
                        job.salary = fetched.salary
                    if fetched.employment_type and not job.employment_type:
                        job.employment_type = fetched.employment_type
                    break
            if not job.description:
                hydrate_missing_descriptions([job])
        except Exception:
            pass

    if not job.description and job.url.startswith(("http://", "https://")):
        try:
            resp = requests.get(job.url, headers=UA, timeout=10)
            if resp.ok and resp.text:
                text = strip_html(resp.text)
                if len(text) >= 120:
                    job.description = text[:16000]
        except Exception:
            pass

    if not job.description:
        summary_lines = [
            f"Role: {job.title}",
            f"Company: {job.company}",
            f"Location: {job.location}",
        ]
        if job.reason:
            summary_lines.append(f"Initial fit summary: {job.reason}")
        if isinstance(job.assessment, dict) and isinstance(job.assessment.get("evidence"), list):
            for ev in job.assessment["evidence"]:
                if isinstance(ev, dict) and ev.get("requirement"):
                    summary_lines.append(f"- {ev['requirement']}")
        return "\n".join(summary_lines)
    return job.description


@router.post("/jobs/{job_id:path}/generate-kit")
def generate_job_kit(job_id: str, request: Request) -> dict[str, Any]:
    """Generate (or regenerate) a tailored Application Kit & evidence for one job."""
    root = get_root(request.app)
    store, threshold, csv_path = _store_and_threshold(root)
    row = store.data.get(job_id)
    if not isinstance(row, dict):
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    profile_path = root / "profile.json"
    if not profile_path.exists():
        raise HTTPException(
            status_code=400,
            detail="profile.json is missing. Complete Step 2 in Setup Wizard first.",
        )
    profile = json.loads(profile_path.read_text(encoding="utf-8-sig"))
    validate_profile(profile)

    _load_env(str(root / ".env"))
    try:
        draft_provider, draft_model = resolve("draft")
    except LLMError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cfg = load_yaml_unique(root / "config.yaml")
    ats_prefix = job_id.split(":", 1)[0].lower() if ":" in job_id else "manual"
    existing_assessment = row.get("assessment") if isinstance(row.get("assessment"), dict) else {}
    job = Job(
        job_id=job_id,
        ats=str(row.get("ats") or ats_prefix),
        company=str(row.get("company") or "Unknown"),
        title=str(row.get("title") or "Untitled Role"),
        location=str(row.get("location") or ""),
        url=str(row.get("url") or ""),
        description="",
        posted_at=row.get("posted_at"),
        salary=row.get("salary"),
        score=row.get("score"),
        reason=row.get("reason"),
        assessment=existing_assessment,
        employment_type=row.get("employment_type"),
    )

    fallback_desc = _hydrate_single_job_description(job)
    has_live_desc = bool(job.description and len(job.description.strip()) >= 120)
    if not job.description:
        job.description = fallback_desc

    # Screen requirements if missing and live JD text was fetched
    existing_ev = existing_assessment.get("evidence") if isinstance(existing_assessment, dict) else None
    if has_live_desc and not existing_ev:
        try:
            screen_provider, screen_model = resolve("screen")
            llm.screen(
                [job],
                profile,
                batch_size=1,
                jd_chars=int(cfg.get("screen_jd_chars", 12000)),
                provider=screen_provider,
                model=screen_model,
                require_evidence=bool(cfg.get("screen_require_evidence", True)),
            )
        except Exception:
            # Keep drafting even if strict screening failed on sparse JD markup
            pass

    llm.draft(
        [job],
        profile,
        jd_chars=int(cfg.get("draft_jd_chars", 12000)),
        provider=draft_provider,
        model=draft_model,
    )
    if not (isinstance(job.draft, dict) and any(bool(v) for v in job.draft.values())):
        raise HTTPException(
            status_code=502,
            detail="Failed to draft application kit with the active LLM provider.",
        )

    row["draft"] = dict(job.draft)
    if isinstance(job.assessment, dict) and job.assessment.get("evidence"):
        row["assessment"] = job.assessment
    if job.score is not None and not row.get("score"):
        row["score"] = job.score
    if job.reason and not row.get("reason"):
        row["reason"] = job.reason
    if job.salary and not row.get("salary"):
        row["salary"] = job.salary

    store.save()
    store.export_csv(csv_path)
    return serialize_job(job_id, row, threshold)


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
