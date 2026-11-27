"""Zero-network tests for cross-source deduplication and CLI --refresh dedupe behavior."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import cli
from jobhunt.fetch import Job
from jobhunt.prefilter import (
    _normalize_company,
    _normalize_title,
    _normalize_url,
    dedupe_jobs,
    prefilter,
)
from jobhunt.providers import Provider
from jobhunt.store import Store


def _mk_job(
    job_id: str = "test:co:1",
    ats: str = "test",
    company: str = "Acme",
    title: str = "Backend Engineer",
    location: str = "Bangalore",
    url: str = "https://example.invalid/jobs/1",
    description: str = "Python",
    salary: str | None = None,
) -> Job:
    return Job(
        job_id=job_id,
        ats=ats,
        company=company,
        title=title,
        location=location,
        url=url,
        description=description,
        salary=salary,
    )


# ----------------------------------------------------------- Tier 1: job_id ---

def test_dedupe_same_job_id():
    j1 = _mk_job(job_id="adzuna:in:101", company="Alpha", title="Role A", url="https://a.invalid/1")
    j2 = _mk_job(job_id="adzuna:in:101", company="Beta", title="Role B", url="https://b.invalid/2")
    j3 = _mk_job(job_id="adzuna:in:102", company="Gamma", title="Role C", url="https://c.invalid/3")

    kept = dedupe_jobs([j1, j2, j3], {})
    assert kept == [j1, j3]
    assert kept[0].company == "Alpha"


# -------------------------------------------------- Tier 2: normalized URL ---

@pytest.mark.parametrize("url_a,url_b", [
    ("http://careers.example.com/jobs/42", "https://careers.example.com/jobs/42"),
    ("https://www.example.com/jobs/42", "https://example.com/jobs/42"),
    ("http://example.com:80/jobs/42", "https://example.com:443/jobs/42"),
    ("https://example.com/jobs/42/", "https://example.com/jobs/42"),
    ("https://example.com/jobs/42#apply", "https://example.com/jobs/42#details"),
    (
        "https://example.com/jobs/42?utm_source=adzuna&utm_medium=cpc&ref=home&gh_src=abc&fbclid=1&gclid=2",
        "https://example.com/jobs/42?source=jsearch&src=feed&trk=x&tracking=y&referrer=r&via=v&campaign=c&medium=m&mc_cid=1&mc_eid=2&igshid=3&_hsenc=4&_hsmi=5&lever-origin=applied&lever-source=li",
    ),
    ("https://example.com/jobs/42?b=2&a=1&utm_campaign=fall", "https://example.com/jobs/42?a=1&b=2"),
])
def test_dedupe_same_url(url_a, url_b):
    j1 = _mk_job(job_id="greenhouse:co:1", company="Alpha", title="Role A", url=url_a)
    j2 = _mk_job(job_id="jsearch:2", company="Alpha Alt", title="Role A Alt", url=url_b)
    assert dedupe_jobs([j1, j2], {}) == [j1]


def test_dedupe_keeps_distinct_substantive_query_params_and_ignores_invalid_urls():
    # Substantive query params differentiate distinct postings on the same path.
    j_gh1 = _mk_job(job_id="src1:1", company="A", title="Role 1", url="https://boards.example.com/job?gh_jid=101")
    j_gh2 = _mk_job(job_id="src2:2", company="B", title="Role 2", url="https://boards.example.com/job?gh_jid=202")
    assert dedupe_jobs([j_gh1, j_gh2], {}) == [j_gh1, j_gh2]

    # Empty, relative, or malformed URLs normalize to "" and must not falsely collide.
    for bad in ("", None, "   ", "/jobs/1", "not a url"):
        assert _normalize_url(bad) == ""

    bad1 = _mk_job(job_id="src1:1", company="Alpha", title="Role 1", url="")
    bad2 = _mk_job(job_id="src2:2", company="Beta", title="Role 2", url="/jobs/2")
    bad3 = _mk_job(job_id="src3:3", company="Gamma", title="Role 3", url="not a url")
    assert dedupe_jobs([bad1, bad2, bad3], {}) == [bad1, bad2, bad3]


def test_dedupe_retains_routing_fragments_but_drops_page_anchors():
    route_one = _mk_job(
        job_id="src1:1", url="https://example.invalid/#/jobs/1",
        company="Alpha", title="Role 1",
    )
    route_two = _mk_job(
        job_id="src2:2", url="https://example.invalid/#/jobs/2",
        company="Beta", title="Role 2",
    )
    route_one_copy = _mk_job(
        job_id="src3:3", url="https://example.invalid/#/jobs/1",
        company="Gamma", title="Role 3",
    )

    assert _normalize_url(route_one.url) != _normalize_url(route_two.url)
    assert dedupe_jobs([route_one, route_two, route_one_copy], {}) == [
        route_one, route_two,
    ]


# ----------------------------------------- Tier 3: normalized company+title ---

def test_dedupe_normalized_company_title():
    # Legal suffixes, parentheticals, and punctuation normalize to the same company stem.
    for name in (
        "Acme Pvt. Ltd.",
        "ACME Technologies India",
        "Acme (India) Inc.",
        "Acme Solutions LLP",
        "Acme Software Systems",
    ):
        assert _normalize_company(name) == "acme"

    # Single-token guard prevents suffix-only names from collapsing to "".
    assert _normalize_company("Software") == "software"
    assert _normalize_company("India") == "india"
    assert _normalize_company("Software Technologies") == "software"
    assert _normalize_company("(Acme)") == "acme"

    # Punctuation / parenthetical title variants normalize identically.
    assert _normalize_title("Software Engineer - Backend") == _normalize_title("Software Engineer (Backend)")
    assert _normalize_title("Software Engineer - Backend") == _normalize_title("Software  Engineer, Backend")

    j_ats = _mk_job(
        job_id="greenhouse:acme:10",
        ats="greenhouse",
        company="Acme (India) Pvt. Ltd.",
        title="Software Engineer - Backend",
        url="https://boards.greenhouse.io/acme/jobs/10",
    )
    j_agg = _mk_job(
        job_id="adzuna:in:999",
        ats="adzuna",
        company="ACME Technologies",
        title="Software Engineer (Backend)",
        url="https://adzuna.in/land/ad/999",
    )
    assert dedupe_jobs([j_ats, j_agg], {}) == [j_ats]


# ----------------------------------------------- distinct & empty-key guards ---

def test_dedupe_different_jobs_kept():
    jobs = [
        _mk_job(job_id="gh:acme:1", company="Acme", title="SDE-1", url="https://ex.invalid/1"),
        _mk_job(job_id="gh:acme:2", company="Acme", title="SDE-2", url="https://ex.invalid/2"),
        _mk_job(job_id="gh:acme:3", company="Acme", title="C++ Developer", url="https://ex.invalid/3"),
        _mk_job(job_id="gh:acme:4", company="Acme", title="C# Developer", url="https://ex.invalid/4"),
        _mk_job(job_id="gh:acme:5", company="Acme", title="C Developer", url="https://ex.invalid/5"),
        _mk_job(job_id="gh:acme:6", company="Acme", title="Backend Engineer", url="https://ex.invalid/6"),
        _mk_job(job_id="gh:acme:7", company="Acme", title="Frontend Engineer", url="https://ex.invalid/7"),
        _mk_job(job_id="gh:beta:8", company="Beta", title="Backend Engineer", url="https://ex.invalid/8"),
    ]
    assert dedupe_jobs(jobs, {}) == jobs

    # Empty-key guarding: missing company or missing title never collides on Tier 3,
    # and missing job_id never collides on Tier 1.
    empty_keys = [
        _mk_job(job_id="", company="", title="Backend Engineer", url="https://ex.invalid/e1"),
        _mk_job(job_id="", company="", title="Backend Engineer", url="https://ex.invalid/e2"),
        _mk_job(job_id="id:3", company="Acme", title="", url="https://ex.invalid/e3"),
        _mk_job(job_id="id:4", company="Acme", title="", url="https://ex.invalid/e4"),
    ]
    assert dedupe_jobs(empty_keys, {}) == empty_keys


def test_dedupe_keeps_same_title_requisitions_in_different_locations():
    bengaluru = _mk_job(job_id="gh:acme:blr", company="Acme", title="Backend Engineer",
                        location="Bengaluru", url="https://acme.invalid/blr")
    hyderabad = _mk_job(job_id="gh:acme:hyd", company="Acme", title="Backend Engineer",
                        location="Hyderabad", url="https://acme.invalid/hyd")

    assert dedupe_jobs([bengaluru, hyderabad], {}) == [bengaluru, hyderabad]
    assert dedupe_jobs([hyderabad], {
        "gh:acme:blr": {"company": "Acme", "title": "Backend Engineer",
                        "location": "Bengaluru", "url": bengaluru.url}
    }) == [hyderabad]


def test_location_dedupe_normalizes_aliases_without_discarding_location_sets():
    bengaluru = _mk_job(
        job_id="gh:acme:blr", company="Acme", title="Backend Engineer",
        location="Bengaluru, Karnataka, India", url="https://acme.invalid/blr",
    )
    bangalore = _mk_job(
        job_id="feed:acme:blr", ats="remotive", company="Acme",
        title="Backend Engineer", location="Bangalore, India, Karnataka",
        url="https://feed.invalid/blr",
    )
    bangalore_pune = _mk_job(
        job_id="feed:acme:multi", ats="remotive", company="Acme",
        title="Backend Engineer", location="Bangalore, Pune, India",
        url="https://feed.invalid/multi",
    )

    assert dedupe_jobs([bengaluru, bangalore, bangalore_pune], {}) == [
        bengaluru, bangalore_pune,
    ]


def test_dedupe_keeps_distinct_workable_postings_in_both_orders():
    first = _mk_job(
        job_id="workable:acme:SHORT1", ats="workable", company="Acme",
        title="Software Engineer", location="Bangalore",
        url="https://apply.workable.com/acme/j/SHORT1/",
    )
    second = _mk_job(
        job_id="workable:acme:SHORT2", ats="workable", company="Acme",
        title="Software Engineer", location="Bangalore",
        url="https://apply.workable.com/acme/j/SHORT2/",
    )

    assert dedupe_jobs([first, second], {}) == [first, second]
    assert dedupe_jobs([second, first], {}) == [second, first]
    assert dedupe_jobs([first, copy.deepcopy(first)], {}) == [first]


def test_dedupe_uses_persisted_application_url_across_sources(tmp_path):
    emailed = _mk_job(
        job_id="greenhouse:acme:1", ats="greenhouse",
        url="https://apply.acme.example/jobs/1",
    )
    jsearch_copy = _mk_job(
        job_id="jsearch:copy-99", ats="jsearch",
        company="Different Company", title="Different Role",
        url="https://apply.acme.example/jobs/1",
    )
    store = Store(tmp_path / "seen.json")
    store.record([emailed], emailed=True)

    assert store.data[emailed.job_id]["url"] == emailed.url
    assert dedupe_jobs([jsearch_copy], store.data) == []


def test_reloaded_store_location_dedupes_cross_source_copy(tmp_path):
    applied = _mk_job(
        job_id="greenhouse:acme:blr",
        company="Acme",
        title="Backend Engineer",
        location="Bangalore",
        url="https://greenhouse.example/jobs/blr",
    )
    copy = _mk_job(
        job_id="workable:acme:blr-copy",
        ats="workable",
        company="Acme",
        title="Backend Engineer",
        location="Bengaluru",
        url="https://workable.example/jobs/blr-copy",
    )
    path = tmp_path / "seen.json"
    Store(path).record([applied], emailed=True)

    reloaded = Store(path)

    assert reloaded.data[applied.job_id]["location"] == "Bangalore"
    assert dedupe_jobs([copy], reloaded.data) == []


def test_locationless_incoming_job_does_not_suppress_later_location():
    locationless = _mk_job(
        job_id="feed:acme:1", company="Acme", title="Security Analyst",
        location="", url="https://feed.example/1",
    )
    located = _mk_job(
        job_id="workable:acme:2", ats="workable", company="Acme",
        title="Security Analyst", location="Bangalore", url="https://workable.example/2",
    )

    assert dedupe_jobs([locationless, located], {}) == [locationless, located]
    assert dedupe_jobs([located, locationless], {}) == [located, locationless]


def test_locationless_seen_row_does_not_suppress_located_requisition():
    located = _mk_job(
        job_id="workable:acme:2", ats="workable", company="Acme",
        title="Security Analyst", location="Bangalore",
        url="https://workable.example/2",
    )
    seen = {
        "feed:acme:1": {
            "company": "Acme",
            "title": "Security Analyst",
            "url": "https://feed.example/1",
        }
    }

    assert dedupe_jobs([located], seen) == [located]


def test_filtering_before_deduplication_preserves_eligible_representation():
    unpaid = _mk_job(job_id="feed:acme:1", company="Acme", title="Intern",
                     url="https://acme.invalid/apply", salary=None)
    paid = _mk_job(job_id="ats:acme:2", company="Acme", title="Intern",
                   url="https://acme.invalid/apply", salary="₹35,000/mo")

    eligible = prefilter([unpaid, paid], {
        "min_stipend": 25000,
        "recognized_companies": ["TrustedCo"],
    })
    assert eligible == [paid]
    assert dedupe_jobs(eligible, {}) == [paid]


# --------------------------------------------- seen_data & non-mutation ---

def test_dedupe_against_seen_data_and_non_mutation():
    seen_data = {
        "greenhouse:acme:1": {
            "company": "Acme Pvt Ltd",
            "title": "Security Intern",
            "url": "https://boards.greenhouse.io/acme/1?utm_source=gh",
        },
        "bad-row": "not-a-dict",
        "partial-row": {"company": "OnlyCompany"},
    }
    seen_snapshot = copy.deepcopy(seen_data)

    jobs = [
        _mk_job(job_id="greenhouse:acme:1", company="Other1", title="Other Role 1", url="https://other.invalid/1"),
        _mk_job(job_id="adzuna:in:2", company="Other2", title="Other Role 2", url="http://www.boards.greenhouse.io/acme/1/"),
        _mk_job(job_id="jsearch:3", company="Acme Technologies", title="Security Intern", url="https://jsearch.invalid/3"),
        _mk_job(job_id="remotive:4", company="NewCo", title="Security Intern", url="https://remotive.invalid/4"),
    ]
    jobs_snapshot = copy.deepcopy(jobs)

    assert dedupe_jobs(jobs, None) == jobs
    assert dedupe_jobs(jobs, {}) == jobs
    assert dedupe_jobs(jobs, seen_data) == [jobs[2], jobs[3]]
    assert seen_data == seen_snapshot
    assert jobs == jobs_snapshot


# ------------------------------------ CLI --refresh & cross-source dedupe ---

class _StubScorer(Provider):
    name = "offline-test"

    def __init__(self, scores: dict[str, float]):
        self.scores = scores
        self.requested_ids: list[str] = []

    def complete(self, model, system, user, max_tokens, json_mode=False):
        batch = json.loads(user.split("JOBS:\n", 1)[1])
        self.requested_ids.extend(j["job_id"] for j in batch)
        return json.dumps([
            {"job_id": j["job_id"], "score": self.scores.get(j["job_id"], 9), "reason": "ok"}
            for j in batch
        ])


def _setup_cli_env(tmp_path, monkeypatch, scores):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "max_per_digest": 10,
        "score_threshold": 7,
        "screen_batch_size": 10,
    }), encoding="utf-8")
    provider = _StubScorer(scores)
    mail = Mock()
    monkeypatch.setattr(cli, "resolve", lambda stage: (provider, "test-model"))
    monkeypatch.setattr(cli.mailer, "send", mail)
    return provider, mail


def test_cli_normal_run_dedupes_cross_source_duplicates_of_seen_jobs(tmp_path, monkeypatch):
    provider, mail = _setup_cli_env(tmp_path, monkeypatch, {"gh:acme:1": 3, "az:in:9": 9})

    # Run 1: gh:acme:1 is rejected (score=3, emailed=False).
    monkeypatch.setattr(cli, "fetch_all_mock", lambda: [
        _mk_job(job_id="gh:acme:1", company="Acme Pvt Ltd", title="Backend Engineer", url="https://acme.example/jobs/1"),
    ])
    assert cli.main(["run", "--mock", "--no-draft", "--send"]) == 0
    assert Store("seen.json").data["gh:acme:1"]["emailed"] is False

    # Run 2 (without --refresh): cross-source duplicate from Adzuna (different job_id, same company+title)
    # must be dropped by dedupe_jobs against store.data.
    provider.requested_ids.clear()
    monkeypatch.setattr(cli, "fetch_all_mock", lambda: [
        _mk_job(job_id="az:in:9", company="Acme Technologies", title="Backend Engineer", url="https://adzuna.in/9"),
    ])
    assert cli.main(["run", "--mock", "--no-draft", "--send"]) == 0
    assert provider.requested_ids == []
    assert mail.call_args.args[0].startswith("No new matches today")


def test_cli_refresh_reconsiders_rejected_but_blocks_applied_and_emailed_across_all_tiers(tmp_path, monkeypatch, capsys):
    scores = {
        "gh:rejected:1": 3,
        "gh:emailed:2": 9,
        "gh:applied:3": 3,
        "az:dup_emailed_url:20": 9,
        "js:dup_applied_ct:30": 9,
        "sp:dup_emailed_id:2": 9,
    }
    provider, mail = _setup_cli_env(tmp_path, monkeypatch, scores)

    # Seed Run 1: gh:rejected:1 is rejected, gh:emailed:2 is sent, and a separate job is marked applied.
    monkeypatch.setattr(cli, "fetch_all_mock", lambda: [
        _mk_job(job_id="gh:rejected:1", company="RejectCo", title="Security Intern", url="https://reject.example/1"),
        _mk_job(job_id="gh:emailed:2", company="EmailCo", title="SDE Intern", url="https://email.example/jobs/2"),
        _mk_job(job_id="gh:applied:3", company="ApplyCo Pvt. Ltd.", title="DevOps Intern", url="https://apply.example/jobs/3"),
    ])
    assert cli.main(["run", "--mock", "--no-draft", "--send"]) == 0
    store = Store("seen.json")
    assert store.data["gh:rejected:1"]["emailed"] is False
    assert store.data["gh:emailed:2"]["emailed"] is True
    assert store.mark_applied("gh:applied:3") is True
    assert store.data["gh:applied:3"]["applied"] is True
    assert store.data["gh:applied:3"]["emailed"] is False

    # Run 2 with --refresh:
    # - gh:rejected:1 is reconsidered (score updated to 9)
    # - gh:emailed:2 (Tier 1 job_id) is blocked
    # - az:dup_emailed_url:20 (Tier 2 normalized URL match to gh:emailed:2) is blocked
    # - js:dup_applied_ct:30 (Tier 3 normalized company+title match to gh:applied:3) is blocked
    provider.scores["gh:rejected:1"] = 9
    provider.requested_ids.clear()
    mail.reset_mock()
    monkeypatch.setattr(cli, "fetch_all_mock", lambda: [
        _mk_job(job_id="gh:rejected:1", company="RejectCo", title="Security Intern", url="https://reject.example/1"),
        _mk_job(job_id="gh:emailed:2", company="EmailCo", title="SDE Intern", url="https://email.example/jobs/2"),
        _mk_job(job_id="az:dup_emailed_url:20", company="EmailCo Mirror", title="Different Title", url="http://www.email.example/jobs/2/?utm_source=adzuna"),
        _mk_job(job_id="js:dup_applied_ct:30", company="ApplyCo Technologies India", title="DevOps Intern", url="https://jsearch.invalid/30"),
    ])
    assert cli.main(["run", "--mock", "--no-draft", "--refresh", "--send"]) == 0
    mail.assert_called_once()
    assert provider.requested_ids == ["gh:rejected:1"]
    assert Store("seen.json").data["gh:rejected:1"]["score"] == 9
    assert Store("seen.json").data["gh:rejected:1"]["emailed"] is True
    assert "gh:rejected:1" in mail.call_args.args[1]
