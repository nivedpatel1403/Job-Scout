"""Stage 2 FastAPI, security middleware, backup, and encrypted CI sync tests."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api import routes_jobs
from jobhunt.sync_crypto import decrypt_bytes, encrypt_bytes


@pytest.fixture()
def isolated_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Point FastAPI app.state.root to an isolated tmp_path workspace."""
    (tmp_path / "config.yaml").write_text(
        "filters:\n  include_titles: ['engineer']\n  exclude_titles: []\n  locations: ['bengaluru']\n  allow_remote: true\nscore_threshold: 6.0\n",
        encoding="utf-8",
    )
    (tmp_path / "companies.yaml").write_text(
        "companies:\n  - {ats: greenhouse, slug: acme, name: Acme}\n",
        encoding="utf-8",
    )
    (tmp_path / "profile.json").write_text(
        json.dumps(
            {
                "name": "Test Candidate",
                "current_title": "Entry Engineer",
                "years_experience": 0,
                "seniority": "entry",
                "education": "B.E. CS",
                "target_titles": ["Software Engineer"],
                "core_skills": ["Python", "FastAPI"],
                "domains": ["Backend"],
                "notable_projects": ["Job Scout"],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "seen.json").write_text(
        json.dumps(
            {
                "greenhouse:acme:101": {
                    "ats": "greenhouse",
                    "first_seen": "2026-12-20T00:00:00+00:00",
                    "company": "Acme",
                    "title": "Software Engineer Intern",
                    "location": "Bengaluru, India",
                    "url": "https://boards.greenhouse.io/acme/jobs/101",
                    "score": 7.5,
                    "reason": "Strong Python fit",
                    "assessment": {"eligibility": "eligible", "evidence": []},
                    "draft": {"fit_summary": "Initial local summary"},
                    "emailed": False,
                    "applied": True,
                    "applied_on": "2026-12-21",
                    "status": "interview",
                    "notes": "Keep my local interview notes!",
                }
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text(
        "LLM_PROVIDER=gemini\nGEMINI_API_KEY=secret-gemini-123\nSMTP_HOST=smtp.example.com\nSMTP_PORT=587\nSMTP_USER=user@example.com\nSMTP_PASS=secret-smtp-456\nMAIL_TO=user@example.com\nSYNC_ENCRYPTION_KEY=my-sync-passphrase\n",
        encoding="utf-8",
    )
    app.state.root = tmp_path
    yield tmp_path
    if hasattr(app.state, "root"):
        delattr(app.state, "root")


def test_health_and_host_origin_checks(isolated_root: Path):
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200

    bad_host = client.get("/api/stats", headers={"Host": "evil.example:8000"})
    assert bad_host.status_code == 403

    bad_origin = client.get("/api/stats", headers={"Origin": "https://evil.example"})
    assert bad_origin.status_code == 403

    ok_origin = client.get("/api/stats", headers={"Origin": "http://127.0.0.1:5173"})
    assert ok_origin.status_code == 200


def test_no_secrets_leaked_and_env_backup_created(isolated_root: Path):
    client = TestClient(app)
    res = client.get("/api/health/providers")
    assert res.status_code == 200
    body = res.text
    assert "secret-gemini-123" not in body
    assert "secret-smtp-456" not in body
    assert "my-sync-passphrase" not in body
    data = res.json()
    assert data["llm_configured"] is True
    assert data["smtp_configured"] is True
    assert data["sync_key_configured"] is True

    post_res = client.post(
        "/api/setup/env",
        json={"llm_provider": "gemini", "api_key": "new-secret-key-999"},
    )
    assert post_res.status_code == 200
    assert "new-secret-key-999" not in post_res.text

    backups = list((isolated_root / "out" / "backups").glob(".env.*.bak"))
    assert len(backups) >= 1


def test_ci_sync_idempotent_preserves_local_status_and_handles_failure(
    isolated_root: Path, monkeypatch: pytest.MonkeyPatch
):
    client = TestClient(app)
    remote_payload = {
        "greenhouse:acme:101": {
            "ats": "greenhouse",
            "first_seen": "2026-12-20T00:00:00+00:00",
            "company": "Acme",
            "title": "Software Engineer Intern",
            "location": "Bengaluru, India",
            "url": "https://boards.greenhouse.io/acme/jobs/101",
            "score": 8.2,
            "reason": "Updated CI reason",
            "assessment": {"eligibility": "eligible", "evidence": []},
            "draft": {"fit_summary": "Updated CI tailored kit"},
            "emailed": True,
            "applied": False,
            "applied_on": None,
            "status": "new",
            "notes": "",
        },
        "lever:beta:202": {
            "ats": "lever",
            "first_seen": "2026-12-26T00:00:00+00:00",
            "company": "Beta",
            "title": "Junior Backend Engineer",
            "location": "Remote",
            "url": "https://jobs.lever.co/beta/202",
            "score": 7.1,
            "reason": "New CI match",
            "assessment": {"eligibility": "eligible", "evidence": []},
            "draft": {"fit_summary": "Beta draft"},
            "emailed": True,
        },
    }
    encrypted = encrypt_bytes(json.dumps(remote_payload).encode("utf-8"), "my-sync-passphrase")

    monkeypatch.setattr(
        routes_jobs,
        "_download_encrypted_ci_store",
        lambda root: (encrypted, 42),
    )

    # First sync adds 202 and updates 101 score/draft while preserving local status/notes
    first = client.post("/api/sync/ci")
    assert first.status_code == 200
    fjson = first.json()
    assert fjson["added"] == 1
    assert fjson["updated"] == 1

    seen_after_first = (isolated_root / "seen.json").read_text(encoding="utf-8")
    parsed_first = json.loads(seen_after_first)
    assert parsed_first["greenhouse:acme:101"]["status"] == "interview"
    assert parsed_first["greenhouse:acme:101"]["notes"] == "Keep my local interview notes!"
    assert parsed_first["greenhouse:acme:101"]["applied"] is True
    assert parsed_first["greenhouse:acme:101"]["draft"]["fit_summary"] == "Updated CI tailored kit"
    assert parsed_first["lever:beta:202"]["draft"]["fit_summary"] == "Beta draft"

    # Second sync changes nothing
    second = client.post("/api/sync/ci")
    assert second.status_code == 200
    sjson = second.json()
    assert sjson["added"] == 0
    assert sjson["updated"] == 0
    assert (isolated_root / "seen.json").read_text(encoding="utf-8") == seen_after_first

    # Failed sync (corrupt encrypted artifact) leaves local seen.json untouched
    monkeypatch.setattr(
        routes_jobs,
        "_download_encrypted_ci_store",
        lambda root: (b"corrupted-not-fernet", 43),
    )
    failed = client.post("/api/sync/ci")
    assert failed.status_code == 502
    assert (isolated_root / "seen.json").read_text(encoding="utf-8") == seen_after_first


def test_sync_crypto_roundtrip_and_wrong_key():
    raw = b'{"hello": "world"}'
    token = encrypt_bytes(raw, "key-one")
    assert decrypt_bytes(token, "key-one") == raw
    with pytest.raises(ValueError):
        decrypt_bytes(token, "wrong-key")


def test_digest_requires_confirmation_and_config_backups(isolated_root: Path):
    client = TestClient(app)
    res = client.post("/api/digest/send", json={"confirm": False})
    assert res.status_code == 400

    cfg = client.get("/api/config").json()
    cfg["llm"]["score_threshold"] = 6.5
    put_res = client.put("/api/config", json=cfg)
    assert put_res.status_code == 200
    assert put_res.json()["llm"]["score_threshold"] == 6.5
    assert list((isolated_root / "out" / "backups").glob("config.yaml.*.bak"))
