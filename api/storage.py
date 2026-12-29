"""Shared storage, backup, CI-drift, and serialization helpers for the FastAPI bridge."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from jobhunt.cli import ConfigError, _UniqueKeyLoader, _construct_unique_mapping

_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)

DEFAULT_ROOT = Path(__file__).resolve().parent.parent

VALID_STATUSES = {
    "new",
    "saved",
    "applied",
    "interview",
    "offer",
    "rejected",
    "skipped",
}

VALID_ATS = {
    "greenhouse",
    "lever",
    "ashby",
    "workable",
    "smartrecruiters",
    "recruitee",
    "rippling",
    "remotive",
    "himalayas",
    "arbeitnow",
    "manual",
}


def get_root(app: Any = None) -> Path:
    """Resolve workspace root (tests can override via app.state.root)."""
    if app is not None:
        custom = getattr(getattr(app, "state", None), "root", None)
        if custom is not None:
            return Path(custom)
    env_root = os.environ.get("JOBSCOUT_ROOT")
    if env_root:
        return Path(env_root)
    return DEFAULT_ROOT


def create_backup(target: Path, root: Path) -> Path | None:
    """Copy target file into out/backups/ with a UTC timestamp before overwriting."""
    if not target.exists():
        return None
    backup_dir = root / "out" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = backup_dir / f"{target.name}.{ts}.bak"
    counter = 1
    while dest.exists():
        dest = backup_dir / f"{target.name}.{ts}.{counter}.bak"
        counter += 1
    shutil.copy2(target, dest)
    return dest


def read_env_map(env_path: Path) -> dict[str, str]:
    """Read key=value pairs from .env without returning secrets to callers."""
    result: dict[str, str] = {}
    if not env_path.exists():
        return result
    for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if (val.startswith('"') and val.endswith('"')) or (
            val.startswith("'") and val.endswith("'")
        ):
            val = val[1:-1]
        if key:
            result[key] = val
    return result


def write_env_updates(env_path: Path, updates: dict[str, str], root: Path) -> None:
    """Back up .env and write/update non-empty key=value entries."""
    create_backup(env_path, root)
    existing_lines = (
        env_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if env_path.exists()
        else []
    )
    clean_updates = {k: str(v).replace("\n", " ").strip() for k, v in updates.items() if k}
    written_keys: set[str] = set()
    new_lines: list[str] = []

    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue
        key, _ = line.split("=", 1)
        key_name = key.strip()
        if key_name in clean_updates:
            val = clean_updates[key_name]
            if val != "":
                new_lines.append(f"{key_name}={val}")
                written_keys.add(key_name)
            else:
                new_lines.append(line)
                written_keys.add(key_name)
        else:
            new_lines.append(line)

    for key_name, val in clean_updates.items():
        if key_name not in written_keys and val != "":
            new_lines.append(f"{key_name}={val}")

    env_path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")


def load_yaml_unique(path: Path) -> dict[str, Any]:
    """Load YAML with duplicate-key rejection matching jobhunt/cli.py."""
    if not path.exists():
        return {}
    raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path.name}: expected a YAML mapping at top level")
    return raw


def load_meta(root: Path) -> dict[str, Any]:
    meta_path = root / "out" / "ui_meta.json"
    if not meta_path.exists():
        return {}
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_meta(root: Path, meta: dict[str, Any]) -> None:
    meta_path = root / "out" / "ui_meta.json"
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def file_sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_ci_drift(root: Path) -> dict[str, Any]:
    """Detect whether local config.yaml, companies.yaml, or profile.json differ from CI."""
    dirty_repo_files: list[str] = []
    if (root / ".git").exists():
        try:
            proc = subprocess.run(
                ["git", "status", "--porcelain", "--", "config.yaml", "companies.yaml"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    name = line[3:].strip() if len(line) > 3 else ""
                    if name:
                        dirty_repo_files.append(name)
        except Exception:
            pass

    meta = load_meta(root)
    profile_path = root / "profile.json"
    current_profile_hash = file_sha256(profile_path)
    synced_profile_hash = meta.get("profile_ci_hash")
    profile_dirty = bool(
        profile_path.exists()
        and current_profile_hash
        and current_profile_hash != synced_profile_hash
    )

    unpushed_files = list(dirty_repo_files)
    instructions: list[str] = []
    if dirty_repo_files:
        files_arg = " ".join(dirty_repo_files)
        instructions.append(
            f"Local changes in {files_arg} are not in CI yet: git add {files_arg} && git commit -m \"Update scout config\" && git push"
        )
    if profile_dirty:
        unpushed_files.append("profile.json (PROFILE_JSON secret)")
        instructions.append(
            "Local profile.json changed: run `gh secret set PROFILE_JSON < profile.json` (or update PROFILE_JSON in GitHub Actions secrets) so CI uses it."
        )

    return {
        "config_dirty": "config.yaml" in dirty_repo_files,
        "companies_dirty": "companies.yaml" in dirty_repo_files,
        "profile_dirty": profile_dirty,
        "unpushed_files": unpushed_files,
        "instructions": instructions,
    }


def load_companies_list(root: Path) -> list[dict[str, Any]]:
    raw = load_yaml_unique(root / "companies.yaml")
    entries = raw.get("companies", [])
    if not isinstance(entries, list):
        return []
    result: list[dict[str, Any]] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        ats = str(item.get("ats") or "greenhouse")
        slug = str(item.get("slug") or "")
        name = str(item.get("name") or item.get("company") or slug)
        enabled = bool(item.get("enabled", True))
        if slug:
            result.append({
                "ats": ats,
                "slug": slug,
                "company": name,
                "enabled": enabled,
            })
    return result


def infer_work_mode(location: str, title: str) -> str:
    text = f"{location} {title}".lower()
    if "remote" in text:
        return "Remote"
    if "hybrid" in text:
        return "Hybrid"
    return "On-site"


def infer_employment_type(row: dict[str, Any]) -> str:
    raw = str(row.get("employment_type") or "").strip().lower()
    title = str(row.get("title") or "").lower()
    if "intern" in raw or re.search(r"\bintern(ship)?\b", title):
        return "Internship"
    if "apprentice" in raw or "apprentice" in title:
        return "Apprenticeship"
    if "part" in raw or "part-time" in title or "part time" in title:
        return "Part-Time"
    return "Full-Time"


def _extract_evidence_skills(evidence_list: list[dict[str, str]], limit: int = 4) -> list[str]:
    """Extract concise matched skill tags from candidate evidence, skipping long prose."""
    skills: list[str] = []
    seen_lower: set[str] = set()
    for ev in evidence_list:
        if ev["status"] not in {"met", "partial"}:
            continue
        raw_ev = ev.get("evidence") or ""
        for part in re.split(r"[|,]", raw_ev):
            token = part.strip()
            if not token or len(token) > 26 or ":" in token:
                continue
            low = token.lower()
            if "not stated" in low or "confirm" in low or low in seen_lower:
                continue
            seen_lower.add(low)
            skills.append(token)
            if len(skills) >= limit:
                return skills
    return skills


def _normalize_verdict(raw: Any) -> str:
    """Normalize backend requirement verdicts ('meets'/'gap'/'met'/'partial'/'missing'/'unknown')."""
    val = str(raw or "unknown").strip().lower()
    mapping = {
        "meets": "met",
        "met": "met",
        "partial": "partial",
        "gap": "missing",
        "missing": "missing",
        "unknown": "unknown",
    }
    return mapping.get(val, "unknown")


def serialize_job(job_id: str, row: dict[str, Any], score_threshold: float = 6.0) -> dict[str, Any]:
    """Normalize a seen.json record into the frontend JobRecord contract."""
    ats_prefix = job_id.split(":", 1)[0].lower() if ":" in job_id else "manual"
    raw_ats = str(row.get("ats") or ats_prefix).lower()
    ats = raw_ats if raw_ats in VALID_ATS else "manual"

    applied = bool(row.get("applied", False))
    raw_status = str(row.get("status") or ("applied" if applied else "new")).lower()
    status = raw_status if raw_status in VALID_STATUSES else ("applied" if applied else "new")

    assessment_raw = row.get("assessment")
    eligibility = "eligible"
    evidence_list: list[dict[str, str]] = []
    if isinstance(assessment_raw, dict):
        elig_val = str(assessment_raw.get("eligibility") or "eligible").lower()
        if elig_val in {"eligible", "uncertain", "ineligible"}:
            eligibility = elig_val
        ev_items = assessment_raw.get("evidence", [])
        if isinstance(ev_items, list):
            for item in ev_items:
                if not isinstance(item, dict):
                    continue
                verdict = _normalize_verdict(item.get("verdict") or item.get("status"))
                evidence_list.append({
                    "requirement": str(item.get("requirement") or ""),
                    "status": verdict,
                    "evidence": str(item.get("candidate_evidence") or item.get("evidence") or ""),
                    "quoted_jd": str(item.get("jd_quote") or item.get("quoted_jd") or item.get("profile_field") or ""),
                })
    elif isinstance(assessment_raw, list):
        for item in assessment_raw:
            if not isinstance(item, dict):
                continue
            verdict = _normalize_verdict(item.get("status") or item.get("verdict"))
            evidence_list.append({
                "requirement": str(item.get("requirement") or ""),
                "status": verdict,
                "evidence": str(item.get("evidence") or item.get("candidate_evidence") or ""),
                "quoted_jd": str(item.get("quoted_jd") or item.get("jd_quote") or ""),
            })

    draft_raw = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    draft = {
        "fit_summary": str(draft_raw.get("fit_summary") or ""),
        "tailored_bullets": [str(x) for x in draft_raw.get("tailored_bullets", []) if x]
        if isinstance(draft_raw.get("tailored_bullets"), list)
        else [],
        "cover_note": str(draft_raw.get("cover_note") or ""),
        "questions_to_ask": [str(x) for x in draft_raw.get("questions_to_ask", []) if x]
        if isinstance(draft_raw.get("questions_to_ask"), list)
        else [],
        "gaps": [str(x) for x in draft_raw.get("gaps", []) if x]
        if isinstance(draft_raw.get("gaps"), list)
        else [],
    }

    skills: list[str] = []
    if isinstance(row.get("skills"), list):
        skills = [str(s) for s in row["skills"] if s][:6]
    elif evidence_list:
        skills = _extract_evidence_skills(evidence_list)

    score_val = float(row.get("score") or 0.0)
    location = str(row.get("location") or "Unknown")
    title = str(row.get("title") or "Untitled Role")
    emp_type = infer_employment_type(row)

    return {
        "job_id": job_id,
        "ats": ats,
        "company": str(row.get("company") or "Unknown"),
        "title": title,
        "location": location,
        "work_mode": infer_work_mode(location, title),
        "experience_label": "Intern / Early-Career" if emp_type == "Internship" else "Entry-Level",
        "employment_type": emp_type,
        "url": str(row.get("url") or ""),
        "salary": str(row.get("salary") or "Not stated"),
        "posted_at": str(row.get("posted_at") or row.get("first_seen") or ""),
        "first_seen": str(row.get("first_seen") or ""),
        "score": score_val,
        "eligibility": eligibility,
        "reason": str(row.get("reason") or ""),
        "skills": skills,
        "emailed": bool(row.get("emailed", False)),
        "applied": applied,
        "applied_on": row.get("applied_on"),
        "status": status,
        "notes": str(row.get("notes") or ""),
        "assessment": evidence_list,
        "draft": draft,
    }


def compute_stats(root: Path, jobs: list[dict[str, Any]], boards_count: int, score_threshold: float) -> dict[str, Any]:
    meta = load_meta(root)
    last_run = meta.get("last_run") if isinstance(meta.get("last_run"), dict) else {}
    drops = last_run.get("drops") if isinstance(last_run.get("drops"), dict) else {}

    new_matches = sum(1 for j in jobs if j["status"] == "new")
    high_fit = sum(1 for j in jobs if j["score"] >= score_threshold)
    applied_count = sum(1 for j in jobs if j["status"] == "applied")
    interview_count = sum(1 for j in jobs if j["status"] == "interview")
    offer_count = sum(1 for j in jobs if j["status"] == "offer")
    applied_total = applied_count + interview_count + offer_count

    scanned = int(drops.get("scanned") or len(jobs))
    prefiltered = int(drops.get("passed_prefilter") or len(jobs))

    return {
        "scanned": scanned,
        "scanned_delta": 0,
        "boards_count": boards_count,
        "prefiltered": prefiltered,
        "new_matches": new_matches,
        "high_fit": high_fit,
        "applied_total": applied_total,
        "interview_count": interview_count,
        "applied_count": applied_count,
        "offer_count": offer_count,
        "last_run_at": str(last_run.get("started_at") or "Not run yet"),
        "last_synced_at": str(meta.get("last_synced_at") or "Never synced"),
        "mock_mode": bool((last_run.get("config") or {}).get("mock", True)),
    }
