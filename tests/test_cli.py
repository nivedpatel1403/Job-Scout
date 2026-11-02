"""Exercise screening, digest delivery and dedupe together, without network."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import cli
from jobhunt.fetch import Job
from jobhunt.providers import LLMError, Provider
from jobhunt.store import Store


class ScreeningProvider(Provider):
    name = "offline-test"

    def __init__(self):
        self.scores = {}
        self.failed_ids = set()
        self.requested_ids = []

    def complete(self, model, system, user, max_tokens, json_mode=False):
        jobs = json.loads(user.split("JOBS:\n", 1)[1])
        ids = [j["job_id"] for j in jobs]
        self.requested_ids.extend(ids)
        if self.failed_ids.intersection(ids):
            raise LLMError("simulated screening failure")
        return json.dumps([
            {"job_id": jid, "score": self.scores.get(jid, 9), "reason": "test score"}
            for jid in ids
        ])


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    provider = ScreeningProvider()
    mail = Mock()
    cfg = {
        "profile_file": "profile.json", "seen_file": "seen.json",
        "digest_file": "out/digest.html", "tracker_csv": "out/tracker.csv",
        "max_per_digest": 1, "score_threshold": 7, "screen_batch_size": 1,
    }
    monkeypatch.setattr(cli, "resolve", lambda stage: (provider, "test-model"))
    monkeypatch.setattr(cli.mailer, "send", mail)

    def run(count=3, send=True, **overrides):
        (tmp_path / "config.yaml").write_text(
            yaml.safe_dump({**cfg, **overrides}), encoding="utf-8")
        # Fresh objects each run, just as the real board parsers would return.
        jobs = [Job(job_id=f"test:acme:{i}", ats="test", company="Acme",
                    title=f"Backend Engineer {i}", location="India",
                    url=f"https://example.invalid/{i}", description="Python backend")
                for i in range(count)]
        monkeypatch.setattr(cli, "fetch_all_mock", lambda: jobs)
        args = ["run", "--mock", "--no-draft"]
        if send:
            args.append("--send")
        status = cli.main(args)
        return status, Store("seen.json").data

    return run, provider, mail


def test_overflow_matches_are_delivered_on_later_runs(pipeline):
    run, provider, mail = pipeline
    provider.scores = {"test:acme:0": 8, "test:acme:1": 10, "test:acme:2": 9}
    for expected_id, expected_count in [("1", 1), ("2", 2), ("0", 3)]:
        status, recorded = run()
        assert status == 0
        assert len(recorded) == expected_count
        assert f"test:acme:{expected_id}" in mail.call_args.args[1]
        assert all(row["emailed"] for row in recorded.values())
    assert mail.call_count == 3
    status, recorded = run()
    assert status == 0 and len(recorded) == 3
    assert mail.call_count == 3


def test_failed_email_exits_unsuccessfully_and_retries_shortlist(pipeline):
    run, provider, mail = pipeline
    provider.scores["test:acme:1"] = 2
    mail.side_effect = OSError("simulated SMTP outage")
    status, recorded = run(count=2)
    assert status == 1
    assert set(recorded) == {"test:acme:1"}
    assert recorded["test:acme:1"]["emailed"] is False

    mail.side_effect = None
    status, recorded = run(count=2)
    assert status == 0
    assert recorded["test:acme:0"]["emailed"] is True
    assert mail.call_count == 2
    assert provider.requested_ids.count("test:acme:1") == 1


@pytest.mark.parametrize("threshold", [0, 7])
def test_failed_screening_is_retried_even_when_other_batches_succeed(pipeline, threshold):
    run, provider, mail = pipeline
    provider.failed_ids.add("test:acme:0")
    status, recorded = run(count=2, score_threshold=threshold)
    assert status == 0
    assert set(recorded) == {"test:acme:1"}
    assert "test:acme:0" not in mail.call_args.args[1]

    provider.failed_ids.clear()
    status, recorded = run(count=2, score_threshold=threshold)
    assert status == 0
    assert set(recorded) == {"test:acme:0", "test:acme:1"}
    assert "test:acme:0" in mail.call_args.args[1]


def test_all_screening_failures_leave_every_job_eligible(pipeline):
    run, provider, mail = pipeline
    provider.failed_ids.update({"test:acme:0", "test:acme:1"})
    status, recorded = run(count=2)
    assert status == 1
    assert recorded == {}
    mail.assert_not_called()
    provider.failed_ids.clear()
    status, recorded = run(count=2, max_per_digest=2)
    assert status == 0 and len(recorded) == 2


def test_preview_consumes_only_displayed_matches_without_marking_them_emailed(pipeline):
    run, provider, mail = pipeline
    status, recorded = run(count=2, send=False)
    assert status == 0
    assert set(recorded) == {"test:acme:0"}
    assert recorded["test:acme:0"]["emailed"] is False
    mail.assert_not_called()
    status, recorded = run(count=2)
    assert status == 0
    assert "test:acme:1" in mail.call_args.args[1]
    assert recorded["test:acme:1"]["emailed"] is True
    assert recorded["test:acme:0"]["emailed"] is False


def test_rejected_jobs_are_recorded_without_an_emailed_flag(pipeline):
    run, provider, mail = pipeline
    provider.scores["test:acme:1"] = 3
    status, recorded = run(count=2)
    assert status == 0
    assert recorded["test:acme:0"]["emailed"] is True
    assert recorded["test:acme:1"]["emailed"] is False
    assert "test:acme:1" not in mail.call_args.args[1]
