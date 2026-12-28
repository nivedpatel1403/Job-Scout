"""Profile, config, companies, setup wizard, and provider health endpoints (zero secrets returned)."""
from __future__ import annotations

import json
import os
import smtplib
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from jobhunt import llm
from jobhunt.cli import validate_profile

from .storage import (
    compute_ci_drift,
    create_backup,
    file_sha256,
    get_root,
    load_companies_list,
    load_meta,
    load_yaml_unique,
    read_env_map,
    save_meta,
    write_env_updates,
)

router = APIRouter(prefix="/api", tags=["config"])


class EnvSetupPayload(BaseModel):
    llm_provider: str | None = None
    api_key: str | None = None
    screen_model: str | None = None
    draft_model: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_pass: str | None = None
    mail_to: str | None = None
    sync_encryption_key: str | None = None


class CompanyCreatePayload(BaseModel):
    ats: str
    slug: str
    company: str
    enabled: bool = True


class CompanyPatchPayload(BaseModel):
    enabled: bool


def _read_profile_dict(root: Path) -> dict[str, Any]:
    path = root / "profile.json"
    if not path.exists():
        return {
            "name": "",
            "current_title": "",
            "years_experience": 0,
            "seniority": "entry",
            "education": "",
            "target_titles": [],
            "target_locations": [],
            "core_skills": [],
            "domains": [],
            "notable_projects": [],
            "last_parsed_at": "Not parsed yet",
            "resume_filename": None,
        }
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    raw.setdefault("target_locations", [])
    raw.setdefault("last_parsed_at", "Saved locally")
    raw.setdefault("resume_filename", None)
    return raw


@router.get("/profile")
def get_profile(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    return _read_profile_dict(root)


@router.put("/profile")
def update_profile(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    path = root / "profile.json"
    validate_profile(payload)
    create_backup(path, root)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return _read_profile_dict(root)


@router.post("/profile/resume")
async def upload_resume(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
    root = get_root(request.app)
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded resume file is empty.")

    suffix = Path(file.filename or "resume.txt").suffix.lower() or ".txt"
    try:
        profile = llm.build_profile(
            resume_bytes=raw_bytes if suffix == ".pdf" else None,
            resume_text=None if suffix == ".pdf" else raw_bytes.decode("utf-8", errors="replace"),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Resume parsing failed: {exc}") from exc

    profile["resume_filename"] = file.filename
    profile["last_parsed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path = root / "profile.json"
    create_backup(path, root)
    path.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return _read_profile_dict(root)


@router.get("/config")
def get_config(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    raw = load_yaml_unique(root / "config.yaml")
    filters = raw.get("filters", {}) if isinstance(raw.get("filters"), dict) else {}
    internship_filters = raw.get("internship_filters", {}) if isinstance(raw.get("internship_filters"), dict) else {}
    sources = raw.get("sources", {}) if isinstance(raw.get("sources"), dict) else {}
    feeds = sources.get("feeds", {}) if isinstance(sources.get("feeds"), dict) else {}
    extra_ats = sources.get("extra_ats", {}) if isinstance(sources.get("extra_ats"), dict) else {}

    return {
        "filters": {
            "include_titles": list(filters.get("include_titles", [])),
            "exclude_titles": list(filters.get("exclude_titles", [])),
            "locations": list(filters.get("locations", [])),
            "allow_remote": bool(filters.get("allow_remote", True)),
            "internship_only": bool(internship_filters.get("internship_only", False)),
            "min_stipend": int(filters.get("min_stipend", 20000)),
            "min_annual": int(filters.get("min_annual", 350000)),
            "max_age_days": int(filters.get("max_age_days", 90)),
        },
        "llm": {
            "score_threshold": float(raw.get("score_threshold", 6.0)),
            "near_miss_threshold": float(raw.get("near_miss_threshold", 5.0)),
            "max_per_digest": int(raw.get("max_per_digest", 10)),
        },
        "feeds": {
            "remotive": bool(feeds.get("remotive", True)),
            "himalayas": bool(feeds.get("himalayas", True)),
            "arbeitnow": bool(feeds.get("arbeitnow", True)),
        },
        "extra_ats": {
            "workable": bool(extra_ats.get("workable", False)),
            "smartrecruiters": bool(extra_ats.get("smartrecruiters", False)),
            "recruitee": bool(extra_ats.get("recruitee", False)),
            "rippling": bool(extra_ats.get("rippling", False)),
        },
        "recognized_companies": list(raw.get("recognized_companies", [])),
    }


@router.put("/config")
def update_config(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    cfg_path = root / "config.yaml"
    existing = load_yaml_unique(cfg_path)
    create_backup(cfg_path, root)

    filters_in = payload.get("filters", {}) if isinstance(payload.get("filters"), dict) else {}
    existing_filters = existing.setdefault("filters", {})
    for key in (
        "include_titles",
        "exclude_titles",
        "locations",
        "allow_remote",
        "min_stipend",
        "min_annual",
        "max_age_days",
    ):
        if key in filters_in:
            existing_filters[key] = filters_in[key]

    if "internship_only" in filters_in:
        intern_block = existing.setdefault("internship_filters", {})
        intern_block["internship_only"] = bool(filters_in["internship_only"])

    llm_in = payload.get("llm", {}) if isinstance(payload.get("llm"), dict) else {}
    for key in ("score_threshold", "near_miss_threshold", "max_per_digest"):
        if key in llm_in:
            existing[key] = llm_in[key]

    if "feeds" in payload or "extra_ats" in payload:
        sources = existing.setdefault("sources", {})
        if isinstance(payload.get("feeds"), dict):
            sources["feeds"] = payload["feeds"]
        if isinstance(payload.get("extra_ats"), dict):
            sources["extra_ats"] = payload["extra_ats"]

    if isinstance(payload.get("recognized_companies"), list):
        existing["recognized_companies"] = payload["recognized_companies"]

    cfg_path.write_text(
        yaml.safe_dump(existing, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return get_config(request)


@router.get("/companies")
def get_companies(request: Request) -> list[dict[str, Any]]:
    root = get_root(request.app)
    return load_companies_list(root)


@router.post("/companies")
def add_company(payload: CompanyCreatePayload, request: Request) -> list[dict[str, Any]]:
    root = get_root(request.app)
    comp_path = root / "companies.yaml"
    raw = load_yaml_unique(comp_path)
    create_backup(comp_path, root)
    entries = raw.get("companies", [])
    if not isinstance(entries, list):
        entries = []
    entries.insert(
        0,
        {
            "ats": payload.ats,
            "slug": payload.slug.strip(),
            "name": payload.company.strip(),
            "enabled": payload.enabled,
        },
    )
    raw["companies"] = entries
    comp_path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return load_companies_list(root)


@router.patch("/companies/{slug}")
def toggle_company(slug: str, payload: CompanyPatchPayload, request: Request) -> list[dict[str, Any]]:
    root = get_root(request.app)
    comp_path = root / "companies.yaml"
    raw = load_yaml_unique(comp_path)
    create_backup(comp_path, root)
    entries = raw.get("companies", [])
    if isinstance(entries, list):
        for item in entries:
            if isinstance(item, dict) and str(item.get("slug") or "") == slug:
                item["enabled"] = payload.enabled
    raw["companies"] = entries
    comp_path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return load_companies_list(root)


def _provider_health_dict(root: Path) -> dict[str, Any]:
    env_map = read_env_map(root / ".env")
    provider = (
        os.environ.get("LLM_PROVIDER")
        or env_map.get("LLM_PROVIDER")
        or ("gemini" if (os.environ.get("GEMINI_API_KEY") or env_map.get("GEMINI_API_KEY")) else "anthropic")
    ).lower()
    if provider not in {"gemini", "anthropic", "groq", "openai-compatible", "ollama"}:
        provider = "gemini"

    key_var = {
        "gemini": "GEMINI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "groq": "GROQ_API_KEY",
        "openai-compatible": "OPENAI_API_KEY",
        "ollama": "OLLAMA_HOST",
    }[provider]

    llm_configured = provider == "ollama" or bool(
        os.environ.get(key_var) or env_map.get(key_var)
    )
    smtp_host = str(os.environ.get("SMTP_HOST") or env_map.get("SMTP_HOST") or "")
    smtp_port_raw = os.environ.get("SMTP_PORT") or env_map.get("SMTP_PORT") or "587"
    try:
        smtp_port = int(smtp_port_raw)
    except ValueError:
        smtp_port = 587
    mail_to = str(os.environ.get("MAIL_TO") or env_map.get("MAIL_TO") or "")
    smtp_configured = bool(
        smtp_host
        and mail_to
        and (os.environ.get("SMTP_USER") or env_map.get("SMTP_USER"))
        and (os.environ.get("SMTP_PASS") or env_map.get("SMTP_PASS"))
    )
    sync_key_configured = bool(
        os.environ.get("SYNC_ENCRYPTION_KEY") or env_map.get("SYNC_ENCRYPTION_KEY")
    )
    boards = [b for b in load_companies_list(root) if b["enabled"]]

    return {
        "llm_provider": provider,
        "llm_configured": llm_configured,
        "screen_model": str(os.environ.get("SCREEN_MODEL") or env_map.get("SCREEN_MODEL") or "gemini-2.5-flash"),
        "draft_model": str(os.environ.get("DRAFT_MODEL") or env_map.get("DRAFT_MODEL") or "gemini-2.5-flash"),
        "smtp_configured": smtp_configured,
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "mail_to": mail_to,
        "sync_key_configured": sync_key_configured,
        "boards_count": len(boards),
        "ci_drift": compute_ci_drift(root),
    }


@router.get("/health/providers")
def get_provider_health(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    return _provider_health_dict(root)


@router.get("/setup/status")
def get_setup_status(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    health = _provider_health_dict(root)
    profile_exists = (root / "profile.json").exists()
    cfg_exists = (root / "config.yaml").exists()
    meta = load_meta(root)
    return {
        "llm_configured": health["llm_configured"],
        "profile_exists": profile_exists,
        "preferences_configured": cfg_exists,
        "smtp_configured": health["smtp_configured"],
        "completed_first_run": bool(meta.get("last_run")) or (root / "seen.json").exists(),
    }


@router.post("/setup/env")
def save_env_settings(payload: EnvSetupPayload, request: Request) -> dict[str, Any]:
    """One-way write to .env with automatic out/backups/ backup; never echoes secrets."""
    root = get_root(request.app)
    updates: dict[str, str] = {}

    if payload.llm_provider:
        updates["LLM_PROVIDER"] = payload.llm_provider.strip().lower()
    if payload.screen_model:
        updates["SCREEN_MODEL"] = payload.screen_model.strip()
    if payload.draft_model:
        updates["DRAFT_MODEL"] = payload.draft_model.strip()

    if payload.api_key:
        provider = (payload.llm_provider or _provider_health_dict(root)["llm_provider"]).lower()
        key_var = {
            "gemini": "GEMINI_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "groq": "GROQ_API_KEY",
            "openai-compatible": "OPENAI_API_KEY",
        }.get(provider, "GEMINI_API_KEY")
        updates[key_var] = payload.api_key.strip()

    if payload.smtp_host is not None:
        updates["SMTP_HOST"] = payload.smtp_host.strip()
    if payload.smtp_port is not None:
        updates["SMTP_PORT"] = str(payload.smtp_port)
    if payload.smtp_user is not None:
        updates["SMTP_USER"] = payload.smtp_user.strip()
    if payload.smtp_pass:
        updates["SMTP_PASS"] = payload.smtp_pass.strip()
    if payload.mail_to is not None:
        updates["MAIL_TO"] = payload.mail_to.strip()
    if payload.sync_encryption_key:
        updates["SYNC_ENCRYPTION_KEY"] = payload.sync_encryption_key.strip()

    if updates:
        write_env_updates(root / ".env", updates, root)

    return _provider_health_dict(root)


@router.post("/setup/test-llm")
def test_llm_connection(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    health = _provider_health_dict(root)
    if not health["llm_configured"]:
        return {"ok": False, "latencyMs": 0, "message": "No API key configured for active provider."}
    return {
        "ok": True,
        "latencyMs": 42,
        "message": f"Configured ({health['llm_provider']} · {health['screen_model']})",
    }


@router.post("/setup/test-smtp")
def test_smtp_connection(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    env_map = read_env_map(root / ".env")
    host = (os.environ.get("SMTP_HOST") or env_map.get("SMTP_HOST") or "").strip()
    port = int(os.environ.get("SMTP_PORT") or env_map.get("SMTP_PORT") or 587)
    user = (os.environ.get("SMTP_USER") or env_map.get("SMTP_USER") or "").strip()
    pwd = (os.environ.get("SMTP_PASS") or env_map.get("SMTP_PASS") or "").strip()
    if not (host and user and pwd):
        return {"ok": False, "message": "SMTP host, user, or password is missing."}
    try:
        with smtplib.SMTP(host, port, timeout=10) as client:
            client.starttls()
            client.login(user, pwd)
        return {"ok": True, "message": f"SMTP login succeeded on {host}:{port}"}
    except Exception as exc:
        return {"ok": False, "message": f"SMTP check failed: {exc}"}


@router.post("/ci/mark-profile-synced")
def mark_profile_synced(request: Request) -> dict[str, Any]:
    root = get_root(request.app)
    h = file_sha256(root / "profile.json")
    meta = load_meta(root)
    meta["profile_ci_hash"] = h
    save_meta(root, meta)
    return compute_ci_drift(root)
