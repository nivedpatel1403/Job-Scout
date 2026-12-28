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

    def run(count=3, send=True, draft=False, refresh=False, **overrides):
        (tmp_path / "config.yaml").write_text(
            yaml.safe_dump({**cfg, **overrides}), encoding="utf-8")
        # Fresh objects each run, just as the real board parsers would return.
        jobs = [Job(job_id=f"test:acme:{i}", ats="test", company="Acme",
                    title=f"Backend Engineer {i}", location="India",
                    url=f"https://example.invalid/{i}", description="Python backend")
                for i in range(count)]
        monkeypatch.setattr(cli, "fetch_all_mock", lambda: jobs)
        args = ["run", "--mock"]
        if not draft:
            args.append("--no-draft")
        if send:
            args.append("--send")
        if refresh:
            args.append("--refresh")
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
    assert mail.call_count == 4
    assert mail.call_args.args[0].startswith("No new matches today")


def test_empty_run_emails_a_nothing_new_digest(pipeline):
    run, _, mail = pipeline
    status, _ = run(count=1)
    assert status == 0
    assert mail.call_count == 1

    status, recorded = run(count=1)
    assert status == 0
    assert recorded["test:acme:0"]["emailed"] is True
    subject, body = mail.call_args.args
    assert subject.startswith("No new matches today")
    assert "no new matches" in body


def test_mock_run_continues_when_optional_companies_file_is_malformed(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
    }), encoding="utf-8")
    (tmp_path / "companies.yaml").write_text("companies: [\n  - name: [broken\n", encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_all_mock", lambda: [])

    status = cli.main(["run", "--mock", "--no-draft"])

    assert status == 0
    assert (tmp_path / "out/digest.html").exists()
    assert "could not be read" in capsys.readouterr().out


def test_mock_run_warns_when_companies_file_is_not_a_mapping(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
    }), encoding="utf-8")
    (tmp_path / "companies.yaml").write_text("- not-a-mapping\n", encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_all_mock", lambda: [])

    status = cli.main(["run", "--mock", "--no-draft"])

    assert status == 0
    assert "must contain a mapping" in capsys.readouterr().out


@pytest.mark.parametrize(("companies_yaml", "warning"), [
    ("[]\n", "must contain a mapping"),
    ("companies: null\n", "companies field must be a list"),
])
def test_required_companies_file_shape_errors_fail_before_fetch(
    tmp_path, monkeypatch, capsys, companies_yaml, warning,
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "companies.yaml").write_text(companies_yaml, encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "sources": {"use_companies_file": True, "feeds": {"remotive": True}},
    }), encoding="utf-8")
    fetch_mock = Mock()
    monkeypatch.setattr(cli, "fetch_configured", fetch_mock)

    status = cli.main(["run", "--no-draft"])

    assert status == 1
    fetch_mock.assert_not_called()
    assert warning in capsys.readouterr().out


def test_feed_only_run_continues_when_optional_companies_file_cannot_be_read(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "companies.yaml").write_text("companies: [\n  - name: [broken\n", encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "sources": {"use_companies_file": False, "feeds": {"remotive": True}},
    }), encoding="utf-8")
    fetch_mock = Mock(return_value=([], {"remotive": 0, "warnings": []}))
    monkeypatch.setattr(cli, "fetch_configured", fetch_mock)

    status = cli.main(["run", "--no-draft"])

    assert status == 0
    fetch_mock.assert_called_once()
    assert fetch_mock.call_args.args[1] == []
    assert "could not be read" in capsys.readouterr().out


def test_http_source_failure_marks_empty_digest_incomplete(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "sources": {"use_companies_file": False, "feeds": {"remotive": True}},
    }), encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_configured", Mock(return_value=(
        [], {"remotive": 0, "warnings": ["remotive -> HTTP 503"]},
    )))
    mail = Mock()
    monkeypatch.setattr(cli.mailer, "send", mail)

    status = cli.main(["run", "--send"])

    assert status == 1
    subject, body = mail.call_args.args
    assert subject.startswith("Search incomplete")
    assert "Search incomplete:" in body
    assert "no new matches in this run" not in body


@pytest.mark.parametrize(("status_code", "expected_status", "expected_subject"), [
    (503, 1, "Search incomplete"),
    (200, 0, "No new matches"),
])
def test_legacy_fetch_all_propagates_http_failures_but_accepts_empty_search(
    tmp_path, monkeypatch, status_code, expected_status, expected_subject,
):
    from jobhunt import fetch

    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "companies.yaml").write_text(
        "companies:\n  - name: Acme\n    ats: greenhouse\n    slug: acme\n",
        encoding="utf-8",
    )
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "filters": {"include_titles": [".*"]},
    }), encoding="utf-8")
    response = Mock(status_code=status_code, json=Mock(return_value={"jobs": []}), close=Mock())
    monkeypatch.setattr(fetch.requests, "get", Mock(return_value=response))

    status = cli.main(["run", "--scorer", "keyword", "--no-draft"])

    assert status == expected_status
    digest_html = (tmp_path / "out/digest.html").read_text(encoding="utf-8")
    if expected_status:
        assert expected_subject in digest_html
    else:
        assert "Search incomplete" not in digest_html
        assert "no new matches in this run" in digest_html


def test_configured_run_rejects_empty_ats_companies_after_invalid_rows_are_filtered(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "companies.yaml").write_text("companies: [not-a-company]\n", encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "sources": {"use_companies_file": True, "feeds": {"remotive": True}},
    }), encoding="utf-8")
    fetch_mock = Mock()
    monkeypatch.setattr(cli, "fetch_configured", fetch_mock)

    assert cli.main(["run", "--no-draft"]) == 1
    fetch_mock.assert_not_called()
    assert "no valid ATS entries" in capsys.readouterr().out


def test_configured_run_rejects_boards_outside_enabled_ats_set(
    tmp_path, monkeypatch, capsys,
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "companies.yaml").write_text(
        "companies:\n  - name: Acme\n    ats: greenhouse\n    slug: acme\n",
        encoding="utf-8",
    )
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "sources": {
            "use_companies_file": False,
            "extra_ats": {"workable": True},
            "feeds": {"remotive": True},
        },
    }), encoding="utf-8")
    fetch_mock = Mock()
    monkeypatch.setattr(cli, "fetch_configured", fetch_mock)

    assert cli.main(["run", "--no-draft"]) == 1
    fetch_mock.assert_not_called()
    assert "no valid ATS entries" in capsys.readouterr().out


def test_cli_rejects_duplicate_sources_before_loading_defaults(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "config.yaml").write_text(
        "profile_file: profile.json\n"
        "sources:\n"
        "  use_companies_file: false\n"
        "sources:\n"
        "  feeds:\n"
        "    himalayas: true\n",
        encoding="utf-8",
    )
    fetch_mock = Mock()
    monkeypatch.setattr(cli, "fetch_configured", fetch_mock)

    assert cli.main(["run", "--no-draft"]) == 1
    fetch_mock.assert_not_called()
    output = capsys.readouterr().out
    assert "configuration error" in output
    assert "duplicate key 'sources'" in output


def test_yaml_explicit_key_overrides_merged_value(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text(
        "defaults: &defaults\n"
        "  profile_file: inherited.json\n"
        "<<: *defaults\n"
        "profile_file: explicit.json\n",
        encoding="utf-8",
    )

    assert cli._cfg(config)["profile_file"] == "explicit.json"


def test_yaml_nested_merge_preserves_explicit_key_provenance(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text(
        "defaults: &defaults\n"
        "  profile_file: inherited.json\n"
        "nested: &nested\n"
        "  <<: *defaults\n"
        "  profile_file: explicit.json\n"
        "<<: *nested\n",
        encoding="utf-8",
    )

    loaded = cli._cfg(config)

    assert loaded["nested"]["profile_file"] == "explicit.json"
    assert loaded["profile_file"] == "explicit.json"


def test_cli_rejects_non_mapping_config_root(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.yaml").write_text("- not-a-mapping\n", encoding="utf-8")

    assert cli.main(["run", "--no-draft"]) == 1
    assert "must contain a mapping at the root" in capsys.readouterr().out


def test_empty_yaml_config_still_loads_as_an_empty_mapping(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("", encoding="utf-8")

    assert cli._cfg(config) == {}


def test_feed_timeout_marks_search_incomplete_and_exits_nonzero(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "sources": {"use_companies_file": False, "feeds": {"remotive": True}},
    }), encoding="utf-8")
    monkeypatch.setattr(cli, "fetch_configured", Mock(return_value=(
        [], {"remotive": 0, "warnings": ["Remotive -> ReadTimeout"]},
    )))

    assert cli.main(["run", "--no-draft"]) == 1
    digest_html = (tmp_path / "out/digest.html").read_text(encoding="utf-8")
    assert "Search incomplete" in digest_html


def test_himalayas_timeout_through_fetch_cli_reports_incomplete_digest(
    tmp_path, monkeypatch, capsys,
):
    import requests
    from jobhunt import fetch

    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "sources": {"use_companies_file": False, "feeds": {"himalayas": True}},
    }), encoding="utf-8")
    monkeypatch.setattr(
        fetch.requests.Session,
        "get",
        Mock(side_effect=requests.ReadTimeout("Himalayas timed out")),
    )
    mail = Mock()
    monkeypatch.setattr(cli.mailer, "send", mail)

    status = cli.main(["run", "--no-draft", "--send"])

    assert status == 1
    subject, body = mail.call_args.args
    assert subject.startswith("Search incomplete")
    assert "Search incomplete:" in body
    output = capsys.readouterr().out
    assert "search incomplete due to source failures" in output
    assert "nothing new today" not in output


def test_failed_empty_digest_email_exits_unsuccessfully(pipeline):
    run, _, mail = pipeline
    status, _ = run(count=1)
    assert status == 0

    mail.side_effect = OSError("simulated SMTP outage")
    status, _ = run(count=1)
    assert status == 1
    assert mail.call_count == 2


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


def test_cli_isolated_board_404_warns_without_exiting_one(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "companies.yaml").write_text(
        "companies:\n  - name: Acme\n    ats: greenhouse\n    slug: acme\n",
        encoding="utf-8",
    )
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "sources": {"use_companies_file": True, "feeds": {"remotive": True}},
    }), encoding="utf-8")

    monkeypatch.setattr(cli, "fetch_configured", Mock(return_value=(
        [], {"ats_boards": 1200, "remotive": 10, "warnings": ["greenhouse/stale -> HTTP 404"]},
    )))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    mail = Mock()
    monkeypatch.setattr(cli.mailer, "send", mail)

    status = cli.main(["run", "--no-draft", "--send"])

    assert status == 0
    subject, body = mail.call_args.args
    assert subject.startswith("No new matches today")
    assert "Search incomplete" not in body
    assert body.count("⚠️ greenhouse/stale -&gt; HTTP 404") == 1
    out = capsys.readouterr().out
    assert "! greenhouse/stale -> HTTP 404" in out
    assert "::warning::greenhouse/stale -> HTTP 404" in out
    assert "python -m jobhunt check-boards" in out


def test_cli_check_boards_reports_suggestions_and_strict_exit(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "companies.yaml").write_text(
        "companies:\n  - name: Enterpret\n    ats: greenhouse\n    slug: enterpret\n",
        encoding="utf-8",
    )
    (tmp_path / "config.yaml").write_text(
        "companies_file: companies.yaml\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        cli,
        "probe_company_boards",
        Mock(return_value=[{
            "ats": "greenhouse",
            "slug": "enterpret",
            "name": "Enterpret",
            "jobs": 0,
            "warnings": ["greenhouse/enterpret -> HTTP 404"],
            "suggestions": [{"ats": "rippling", "slug": "enterpret-careers", "jobs": 12}],
        }]),
    )

    assert cli.main(["check-boards"]) == 0
    out = capsys.readouterr().out
    assert "checked 1 boards: 0 healthy, 1 failed, 0 empty" in out
    assert "-> try {ats: rippling, slug: enterpret-careers, name: Enterpret} (12 jobs)" in out
    assert cli.main(["check-boards", "--strict"]) == 1


@pytest.mark.parametrize("threshold", [0, 7])
def test_failed_screening_is_retried_even_when_other_batches_succeed(pipeline, threshold):
    run, provider, mail = pipeline
    provider.failed_ids.add("test:acme:0")
    status, recorded = run(count=2, score_threshold=threshold)
    assert status == 1
    assert set(recorded) == {"test:acme:1"}
    assert "test:acme:0" not in mail.call_args.args[1]
    subject, body = mail.call_args.args
    assert subject.startswith("Search incomplete")
    assert "Screening incomplete: 1 posting(s) could not be validated" in body
    assert "test:acme:0" not in recorded

    provider.failed_ids.clear()
    status, recorded = run(count=2, score_threshold=threshold)
    assert status == 0
    assert set(recorded) == {"test:acme:0", "test:acme:1"}
    assert "test:acme:0" in mail.call_args.args[1]


def test_partial_screening_with_no_matches_sends_incomplete_digest(pipeline):
    run, provider, mail = pipeline
    provider.failed_ids.add("test:acme:0")
    provider.scores["test:acme:1"] = 3

    status, recorded = run(count=2)

    assert status == 1
    assert set(recorded) == {"test:acme:1"}
    subject, body = mail.call_args.args
    assert subject.startswith("Search incomplete")
    assert "Screening incomplete: 1 posting(s) could not be validated" in body
    assert "No new matches today" not in subject
    assert "test:acme:0" not in recorded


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


def test_preview_does_not_record_shortlisted_or_near_miss_jobs(pipeline):
    run, provider, mail = pipeline
    provider.scores = {"test:acme:0": 9.0, "test:acme:1": 5.5, "test:acme:2": 3.0}

    status, recorded = run(count=3, send=False)
    assert status == 0
    mail.assert_not_called()
    assert set(recorded) == {"test:acme:2"}
    assert recorded["test:acme:2"]["emailed"] is False

    status, recorded = run(count=3, send=True)
    assert status == 0
    mail.assert_called_once()
    body = mail.call_args.args[1]
    assert "test:acme:0" in body
    assert "Near misses (5.0–5.9)" in body
    assert "Backend Engineer 1" in body
    assert recorded["test:acme:0"]["emailed"] is True
    assert recorded["test:acme:1"]["emailed"] is False
    assert recorded["test:acme:2"]["emailed"] is False


def test_failed_email_does_not_record_shortlist_or_near_misses(pipeline):
    run, provider, mail = pipeline
    provider.scores = {"test:acme:0": 8.5, "test:acme:1": 5.5, "test:acme:2": 2.0}
    mail.side_effect = OSError("simulated SMTP outage")

    status, recorded = run(count=3, send=True)
    assert status == 1
    assert set(recorded) == {"test:acme:2"}

    mail.side_effect = None
    status, recorded = run(count=3, send=True)
    assert status == 0
    assert set(recorded) == {"test:acme:0", "test:acme:1", "test:acme:2"}
    assert recorded["test:acme:0"]["emailed"] is True
    assert recorded["test:acme:1"]["emailed"] is False
    body = mail.call_args.args[1]
    assert "test:acme:0" in body
    assert "Backend Engineer 1" in body


def test_failed_draft_does_not_record_near_misses(pipeline, monkeypatch):
    run, screen_provider, mail = pipeline
    screen_provider.scores = {"test:acme:0": 8.0, "test:acme:1": 5.5, "test:acme:2": 2.0}
    draft_provider = Mock(name="draft-provider")
    draft_provider.complete.side_effect = LLMError("HTTP 503")
    monkeypatch.setattr(cli, "resolve", lambda stage: (
        screen_provider if stage == "screen" else draft_provider, "test-model"))

    status, recorded = run(count=3, draft=True, send=True)
    assert status == 1
    mail.assert_not_called()
    assert set(recorded) == {"test:acme:2"}


def test_near_misses_are_capped_at_ten_not_drafted_and_set_subject(pipeline, monkeypatch):
    run, screen_provider, mail = pipeline
    draft_provider = Mock(name="draft-provider")
    monkeypatch.setattr(cli, "resolve", lambda stage: (
        screen_provider if stage == "screen" else draft_provider, "test-model"))
    screen_provider.scores = {f"test:acme:{i}": 5.0 + (i % 10) * 0.09 for i in range(12)}

    status, recorded = run(count=12, draft=True, send=True, score_threshold=6.0)
    assert status == 0
    draft_provider.complete.assert_not_called()
    subject, body = mail.call_args.args
    assert subject.startswith("0 top matches, 10 near misses — ")
    assert "Near misses (5.0–5.9)" in body
    assert "Links only — no application kit drafted." in body
    assert "Drops:" in body
    assert len(recorded) == 10
    assert all(row["emailed"] is False for row in recorded.values())


def test_rejected_jobs_are_recorded_without_an_emailed_flag(pipeline):
    run, provider, mail = pipeline
    provider.scores["test:acme:1"] = 3
    status, recorded = run(count=2)
    assert status == 0
    assert recorded["test:acme:0"]["emailed"] is True
    assert recorded["test:acme:1"]["emailed"] is False
    assert "test:acme:1" not in mail.call_args.args[1]


def test_real_connection_failure_returns_cleanly_and_next_run_retries(pipeline, monkeypatch, capsys):
    import time
    import requests
    from jobhunt import providers

    run, _, mail = pipeline
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-test-key")
    monkeypatch.setattr(cli, "resolve", lambda stage: (providers.GeminiProvider(), "test-model"))
    monkeypatch.setattr(time, "sleep", Mock())
    body = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps([
        {"job_id": "test:acme:0", "score": 9, "reason": "fits"}
    ])}]}}]}
    response = Mock(status_code=200, json=Mock(return_value=body))
    post = Mock(side_effect=[requests.ConnectionError("remote disconnected") for _ in range(3)] +
                           [response])
    monkeypatch.setattr(providers.requests, "post", post)

    status, recorded = run(count=1)
    assert status == 1
    assert recorded == {}
    mail.assert_not_called()
    output = capsys.readouterr().out
    assert "screen batch 1 failed" in output
    assert "screening produced no usable scores" in output
    assert "Traceback" not in output

    status, recorded = run(count=1)
    assert status == 0
    assert recorded["test:acme:0"]["emailed"] is True
    assert post.call_count == 4
    assert mail.call_count == 1


def test_failed_draft_remains_pending_until_a_later_run_succeeds(pipeline, monkeypatch):
    run, screen_provider, mail = pipeline
    draft_provider = Mock(name="draft-provider")
    draft_provider.complete.side_effect = [LLMError("HTTP 503"), json.dumps({"cover_note": "A real kit"})]
    monkeypatch.setattr(cli, "resolve", lambda stage: (
        screen_provider if stage == "screen" else draft_provider, "test-model"))

    status, recorded = run(count=1, draft=True)
    assert status == 1
    assert recorded == {}
    mail.assert_not_called()
    assert not Path("out/digest.html").exists()

    status, recorded = run(count=1, draft=True)
    assert status == 0
    assert recorded["test:acme:0"]["emailed"] is True
    assert "A real kit" in mail.call_args.args[1]


def test_partial_draft_failure_delivers_only_completed_kits(pipeline, monkeypatch):
    run, screen_provider, mail = pipeline
    draft_provider = Mock(name="draft-provider")
    draft_provider.complete.side_effect = [LLMError("HTTP 503"),
                                          '{"cover_note":"Second kit"}',
                                          '{"cover_note":"Retried first kit"}']
    monkeypatch.setattr(cli, "resolve", lambda stage: (
        screen_provider if stage == "screen" else draft_provider, "test-model"))

    status, recorded = run(count=2, draft=True, max_per_digest=2)
    assert status == 0
    assert set(recorded) == {"test:acme:1"}
    assert "test:acme:0" not in mail.call_args.args[1]
    assert "Second kit" in mail.call_args.args[1]

    status, recorded = run(count=2, draft=True, max_per_digest=2)
    assert status == 0
    assert set(recorded) == {"test:acme:0", "test:acme:1"}
    assert "test:acme:1" not in mail.call_args.args[1]
    assert "Retried first kit" in mail.call_args.args[1]


def test_refresh_reconsiders_old_rejections_and_updates_scores(pipeline):
    run, provider, mail = pipeline
    provider.scores["test:acme:0"] = 2
    status, recorded = run(count=1, send=False)
    first_seen = recorded["test:acme:0"]["first_seen"]
    provider.scores["test:acme:0"] = 9
    # Dry-run refresh must not overwrite/consume shortlisted matches without --send.
    status, recorded = run(count=1, send=False, refresh=True)
    assert status == 0
    assert recorded["test:acme:0"]["score"] == 2
    mail.assert_not_called()
    # Sending refresh emails and updates the stored record while keeping first_seen.
    status, recorded = run(count=1, send=True, refresh=True)
    assert status == 0
    assert recorded["test:acme:0"]["score"] == 9
    assert recorded["test:acme:0"]["first_seen"] == first_seen
    mail.assert_called_once()


def test_refresh_does_not_resend_emailed_or_applied_jobs(pipeline):
    run, provider, mail = pipeline
    status, recorded = run(count=2, max_per_digest=2)
    store = Store("seen.json")
    store.mark_applied("test:acme:0")
    calls = len(provider.requested_ids)
    status, recorded = run(count=2, refresh=True)
    assert status == 0
    assert len(provider.requested_ids) == calls
    assert mail.call_count == 2
    assert mail.call_args.args[0].startswith("No new matches today")
    assert recorded["test:acme:0"]["applied"] is True


def test_limit_must_be_positive():
    with pytest.raises(SystemExit):
        cli.main(["run", "--mock", "--limit", "0"])
    with pytest.raises(SystemExit):
        cli.main(["run", "--mock", "--limit", "-3"])


def test_validate_profile_schema():
    valid = {
        "name": "Jane",
        "core_skills": ["Python", "FastAPI"],
        "years_experience": 1.5,
        "target_titles": ["Backend Engineer Intern"],
        "seniority": "intern",
        "domains": ["security"],
        "notable_projects": ["Project A"],
        "education": "BS CS",
    }
    assert cli.validate_profile(valid) == valid

    with pytest.raises(ValueError, match="JSON object"):
        cli.validate_profile("not a dict")
    with pytest.raises(ValueError, match="cannot be empty"):
        cli.validate_profile({})
    with pytest.raises(ValueError, match="core_skills"):
        cli.validate_profile({"core_skills": "Python"})
    with pytest.raises(ValueError, match="years_experience"):
        cli.validate_profile({"years_experience": -1})
    with pytest.raises(ValueError, match="target_titles"):
        cli.validate_profile({"target_titles": "Engineer"})
