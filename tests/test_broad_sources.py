"""Zero-network tests for expanded ATS, public feed, and aggregator job sources."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import digest, fetch
from jobhunt.fetch import (
    ENDPOINTS,
    UA,
    Job,
    fetch_all,
    fetch_arbeitnow,
    fetch_board,
    fetch_configured,
    fetch_himalayas,
    fetch_remotive,
    parse_arbeitnow,
    parse_himalayas,
    parse_recruitee,
    parse_remotive,
    parse_rippling,
    parse_smartrecruiters,
    parse_workable,
)
from jobhunt.prefilter import extract_stipend, prefilter


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block any accidental HTTP request."""
    blocked = Mock(side_effect=AssertionError("Unexpected network call"))
    monkeypatch.setattr(fetch.requests, "get", blocked)
    monkeypatch.setattr(fetch.requests.Session, "get", blocked)
    yield blocked
    blocked.assert_not_called()


def _mk_response(status_code: int = 200, body=None) -> Mock:
    return Mock(status_code=status_code, json=Mock(return_value=body), close=Mock())


# ------------------------------------------------------------------ parsers ---

def test_parse_workable():
    body = {
        "results": [
            {
                "shortcode": "ABC123",
                "id": 999,
                "title": "Security Engineer Intern",
                "location": {
                    "city": "Bengaluru",
                    "region": "Karnataka",
                    "country": "India",
                },
                "telecommuting": False,
                "description": "<p>Build <strong>security</strong> tools.</p>",
                "requirements": "<ul><li>Python</li></ul>",
                "benefits": "<p>Health cover</p>",
                "published_on": "2026-11-20",
                "salary": "₹35,000/month",
            },
            {
                "id": 42,
                "title": "Remote Backend Engineer",
                "city": "Pune",
                "country": "India",
                "workplace_type": "remote",
                "descriptionText": "Plain text description",
                "created_at": 1732060800000,  # 2024-11-20T00:00:00Z in ms
            },
        ]
    }
    jobs = parse_workable("acme-sec", "Acme Sec", body)
    assert len(jobs) == 2

    j0 = jobs[0]
    assert isinstance(j0, Job)
    assert j0.job_id == "workable:acme-sec:ABC123"
    assert j0.ats == "workable"
    assert j0.company == "Acme Sec"
    assert j0.title == "Security Engineer Intern"
    assert j0.location == "Bengaluru, Karnataka, India"
    assert j0.url == "https://apply.workable.com/acme-sec/j/ABC123/"
    assert "Build security tools." in j0.description
    assert "Python" in j0.description
    assert "Health cover" in j0.description
    assert "<" not in j0.description
    assert j0.posted_at == "2026-11-20"
    assert j0.salary == "₹35,000/month"

    j1 = jobs[1]
    assert j1.job_id == "workable:acme-sec:42"
    assert j1.location == "Pune, India (Remote)"
    assert j1.url == ""
    assert j1.description == "Plain text description"
    assert j1.posted_at == "2024-11-20"

    # Also accepts `jobs` key instead of `results` and falls back company to slug.
    alt = parse_workable("acme-sec", "", {"jobs": [{"shortcode": "XYZ", "title": "SRE", "url": "https://x.test/1"}]})
    assert len(alt) == 1
    assert alt[0].company == "acme-sec"
    assert alt[0].url == "https://x.test/1"


def test_parse_smartrecruiters():
    body = {
        "content": [
            {
                "id": "sr-101",
                "name": "Software Engineer Intern",
                "location": {"city": "Bengaluru", "region": "KA", "country": "in", "remote": True},
                "releasedDate": "2026-11-21T08:00:00Z",
                "salary": "₹40,000/mo",
                "jobAd": {
                    "sections": {
                        "companyDescription": {"text": "<p>Leading cloud firm.</p>"},
                        "qualifications": {"text": "<ul><li>Go or Python</li></ul>"},
                    }
                },
            },
            {
                "id": "sr-102",
                "title": "Detection Engineer",
                "location": "Hyderabad, India",
                "applyUrl": "https://apply.example/sr-102",
                "description": "<p>Fallback description</p>",
            },
        ]
    }
    jobs = parse_smartrecruiters("cloudco", "CloudCo", body)
    assert len(jobs) == 2

    j0 = jobs[0]
    assert j0.job_id == "smartrecruiters:cloudco:sr-101"
    assert j0.ats == "smartrecruiters"
    assert j0.company == "CloudCo"
    assert j0.title == "Software Engineer Intern"
    assert j0.location == "Bengaluru, KA, India (Remote)"
    assert j0.url == "https://jobs.smartrecruiters.com/cloudco/sr-101"
    assert "Leading cloud firm." in j0.description
    assert "Go or Python" in j0.description
    assert j0.posted_at == "2026-11-21T08:00:00Z"
    assert j0.salary == "₹40,000/mo"

    j1 = jobs[1]
    assert j1.job_id == "smartrecruiters:cloudco:sr-102"
    assert j1.title == "Detection Engineer"
    assert j1.location == "Hyderabad, India"
    assert j1.url == "https://apply.example/sr-102"
    assert j1.description == "Fallback description"


def test_smartrecruiters_detail_uses_safe_url_and_prefers_apply_url():
    list_response = _mk_response(200, {
        "content": [{
            "id": "sr-201",
            "name": "Security Engineer",
            "ref": "https://attacker.example/redirect",
        }],
        "totalFound": 1,
    })
    detail_response = _mk_response(200, {
        "jobAd": {"sections": {"description": {"text": "Build security tools."}}},
        "applyUrl": "https://apply.example/sr-201",
        "postingUrl": "https://jobs.example/sr-201",
    })
    session = Mock(get=Mock(side_effect=[list_response, detail_response]))

    jobs = fetch_board("smartrecruiters", "cloudco", "CloudCo", session=session)

    assert jobs[0].url == "https://apply.example/sr-201"
    assert jobs[0].description == "Build security tools."
    assert session.get.call_args_list[1].args[0] == (
        "https://api.smartrecruiters.com/v1/companies/cloudco/postings/sr-201"
    )
    assert session.get.call_args_list[1].kwargs["allow_redirects"] is False


def test_smartrecruiters_detail_uses_posting_url_when_apply_url_is_missing():
    list_response = _mk_response(200, {
        "content": [{"id": "sr-202", "name": "Engineer", "ref": "untrusted-ref"}],
        "totalFound": 1,
    })
    detail_response = _mk_response(200, {"postingUrl": "https://jobs.example/sr-202"})
    session = Mock(get=Mock(side_effect=[list_response, detail_response]))

    jobs = fetch_board("smartrecruiters", "cloudco", "CloudCo", session=session)

    assert jobs[0].url == "https://jobs.example/sr-202"


def test_smartrecruiters_failed_detail_attempt_counts_toward_limit():
    list_response = _mk_response(200, {
        "content": [
            {"id": "sr-301", "name": "Engineer", "ref": "https://ignored.example/1"},
            {"id": "sr-302", "name": "Engineer", "ref": "https://ignored.example/2"},
        ],
        "totalFound": 2,
    })
    failed_detail = _mk_response(503, {})
    session = Mock(get=Mock(side_effect=[list_response, failed_detail]))
    warnings = []

    jobs = fetch._fetch_smartrecruiters_board(
        "cloudco", "CloudCo", session, warnings, max_details=1,
    )

    assert len(jobs) == 2
    assert session.get.call_count == 2
    assert any("HTTP 503" in warning for warning in warnings)


def test_smartrecruiters_does_not_retry_detail_id_on_a_later_page():
    first_page = _mk_response(200, {
        "content": [{"id": "sr-303", "name": "Engineer", "ref": "detail-ref"}],
        "totalFound": 2,
    })
    second_page = _mk_response(200, {
        "content": [{"id": "sr-303", "name": "Engineer", "ref": "detail-ref"}],
        "totalFound": 2,
    })
    session = Mock(get=Mock(side_effect=[
        first_page,
        requests.ReadTimeout("detail timed out"),
        second_page,
    ]))
    warnings = []

    jobs = fetch._fetch_smartrecruiters_board(
        "cloudco", "CloudCo", session, warnings, max_pages=2, max_details=2,
    )

    assert [job.job_id for job in jobs] == ["smartrecruiters:cloudco:sr-303"]
    assert session.get.call_count == 3
    assert warnings == ["smartrecruiters/cloudco/sr-303 details -> ReadTimeout"]


def test_parse_recruitee():
    body = {
        "offers": [
            {
                "id": 7711,
                "title": "Backend Engineer",
                "locations": [
                    {"name": "Bengaluru, India"},
                    {"city": "Hyderabad", "state": "TS", "country": "India"},
                ],
                "remote": False,
                "careers_url": "https://acme.recruitee.com/o/backend-engineer",
                "description": "<p>Design APIs.</p>",
                "requirements": "<p>2 years Python.</p>",
                "published_at": "2026-11-18T12:00:00Z",
                "min_salary": 800000,
                "max_salary": 1200000,
                "salary_currency": "INR",
                "salary_period": "YEAR",
            },
            {
                "id": 7712,
                "title": "Security Trainee",
                "workplace_type": "remote",
                "url": "https://acme.recruitee.com/o/security-trainee",
                "salary": "₹30,000/month",
            },
        ]
    }
    jobs = parse_recruitee("acme", "Acme", body)
    assert len(jobs) == 2

    j0 = jobs[0]
    assert j0.job_id == "recruitee:acme:7711"
    assert j0.ats == "recruitee"
    assert j0.company == "Acme"
    assert j0.location == "Bengaluru, India; Hyderabad, TS, India"
    assert j0.url == "https://acme.recruitee.com/o/backend-engineer"
    assert "Design APIs." in j0.description
    assert "2 years Python." in j0.description
    assert j0.posted_at == "2026-11-18T12:00:00Z"
    assert j0.salary == "₹800,000 - ₹1,200,000/yr"

    j1 = jobs[1]
    assert j1.job_id == "recruitee:acme:7712"
    assert j1.location == "Remote"
    assert j1.salary == "₹30,000/month"


def test_parse_remotive():
    body = {
        "jobs": [
            {
                "id": 501,
                "company_name": "RemoteSec",
                "title": "AppSec Intern",
                "candidate_required_location": "",
                "url": "https://remotive.com/jobs/501",
                "description": "<p>Security &amp; Python</p>",
                "publication_date": "2026-11-22T10:00:00",
                "salary": "$3,000/month",
            },
            {
                "id": 502,
                "company_name": "GlobalOrg",
                "title": "Backend Developer",
                "candidate_required_location": "Worldwide",
                "url": "https://remotive.com/jobs/502",
                "description": "FastAPI",
                "publication_date": "2026-11-21",
            },
            {
                "id": 503,
                "company_name": "USOnlyCo",
                "title": "Software Engineer",
                "candidate_required_location": "USA Only",
                "url": "https://remotive.com/jobs/503",
                "description": "Go",
            },
        ]
    }
    jobs = parse_remotive(body)
    assert len(jobs) == 3

    assert jobs[0].job_id == "remotive:501"
    assert jobs[0].ats == "remotive"
    assert jobs[0].location == "Remote"
    assert jobs[0].description == "Security & Python"
    assert jobs[0].salary == "$3,000/month"

    # Global synonyms normalize to "Remote (<word>)"; country restrictions stay explicit.
    assert jobs[1].location == "Remote (Worldwide)"
    assert jobs[2].location == "USA Only"


def test_ashby_blank_job_url_uses_trimmed_apply_url_for_id_and_link():
    jobs = fetch.parse_ashby("acme", "Acme", {"jobs": [{
        "title": "Security Engineer",
        "jobUrl": "  ",
        "applyUrl": " https://jobs.example/apply/1 ",
    }]})

    assert len(jobs) == 1
    assert jobs[0].job_id == "ashby:acme:https://jobs.example/apply/1"
    assert jobs[0].url == "https://jobs.example/apply/1"


@pytest.mark.parametrize(("body", "expected_warnings"), [
    ({"jobs": []}, []),
    ({"jobs": "not-a-list"}, ["greenhouse/acme -> invalid response envelope"]),
])
def test_ats_fetch_validates_response_envelope(body, expected_warnings):
    session = Mock()
    session.get.return_value = _mk_response(200, body)
    warnings = []

    assert fetch_board(
        "greenhouse", "acme", session=session, warnings=warnings,
    ) == []
    assert warnings == expected_warnings


def test_ats_fetch_retries_read_timeout_then_succeeds(monkeypatch):
    session = Mock()
    session.get.side_effect = [
        requests.ReadTimeout("temporarily stalled"),
        _mk_response(200, {"jobs": []}),
    ]
    sleep = Mock()
    monkeypatch.setattr(fetch.time, "sleep", sleep)
    warnings = []

    assert fetch_board(
        "greenhouse", "acme", session=session, warnings=warnings,
    ) == []

    assert session.get.call_count == 2
    sleep.assert_called_once_with(1)
    assert warnings == []


def test_parse_himalayas():
    body = {
        "jobs": [
            {
                "id": "him-1",
                "companyName": "CloudScale",
                "title": "Platform Intern",
                "locationRestrictions": ["IN"],
                "applicationLink": "https://apply.himalayas.app/1",
                "description": "<p>Kubernetes &amp; Go</p>",
                "pubDate": 1732060800,
                "minSalary": 600000,
                "maxSalary": 900000,
                "salaryCurrency": "INR",
            },
            {
                "slug": "him-slug-2",
                "companyName": "USCorp",
                "title": "Security Analyst",
                "locationRestrictions": [{"alpha2": "US"}],
                "guid": "https://himalayas.app/jobs/2",
                "excerpt": "Excerpt fallback",
                "pubDate": 1732060800000,
            },
            {
                "slug": "him-slug-3",
                "companyName": "AnywhereCo",
                "title": "Python Engineer",
                "locationRestrictions": [],
                "url": "https://himalayas.app/jobs/3",
            },
        ]
    }
    jobs = parse_himalayas(body)
    assert len(jobs) == 3

    assert jobs[0].job_id == "himalayas:him-1"
    assert jobs[0].ats == "himalayas"
    assert jobs[0].location == "India (Remote)"
    assert jobs[0].url == "https://apply.himalayas.app/1"
    assert jobs[0].description == "Kubernetes & Go"
    assert jobs[0].posted_at == "2024-11-20"
    assert jobs[0].salary == "₹600,000 - ₹900,000/yr"

    # Country restriction preserved with Remote suffix so prefilter can enforce country rules.
    assert jobs[1].job_id == "himalayas:him-slug-2"
    assert jobs[1].location == "US (Remote)"
    assert jobs[1].url == "https://himalayas.app/jobs/2"
    assert jobs[1].description == "Excerpt fallback"
    assert jobs[1].posted_at == "2024-11-20"

    assert jobs[2].job_id == "himalayas:him-slug-3"
    assert jobs[2].location == "Remote"
    assert jobs[2].url == "https://himalayas.app/jobs/3"


@pytest.mark.parametrize("country_restrictions,offsets,expected", [
    (["IN"], [5.5], "India (Remote)"),
    (["IN"], [5], "India (Remote)"),
    ([], [5.5], "Remote"),
    ([], [5.5, 5], "Remote"),
])
def test_himalayas_timezone_restrictions_are_separate_from_country_label(
    country_restrictions, offsets, expected,
):
    job = parse_himalayas({"jobs": [{
        "id": "tz-role",
        "title": "Software Engineer",
        "companyName": "CloudScale",
        "locationRestrictions": country_restrictions,
        "timezoneRestrictions": offsets,
        "employmentType": "Intern",
    }]})[0]

    assert job.location == expected
    assert job.employment_type == "Intern"
    assert job.location_restrictions == tuple(
        "India" if country == "IN" else country
        for country in country_restrictions
    )
    assert job.timezone_restrictions == tuple(f"UTC{offset:+g}" for offset in offsets)


def test_himalayas_timezone_restrictions_do_not_exclude_india_when_empty():
    job = parse_himalayas({"jobs": [{
        "id": "india-role",
        "title": "Software Engineer",
        "companyName": "CloudScale",
        "locationRestrictions": ["IN"],
        "timezoneRestrictions": [],
    }]})[0]

    assert job.location == "India (Remote)"


def test_himalayas_timezone_eligibility_is_independent_of_remote_label():
    jobs = parse_himalayas({"jobs": [
        {
            "id": "india-offset",
            "title": "Software Engineer",
            "locationRestrictions": [],
            "timezoneRestrictions": [5.5],
        },
        {
            "id": "other-offset",
            "title": "Software Engineer",
            "locationRestrictions": [],
            "timezoneRestrictions": [-8],
        },
        {
            "id": "unrestricted",
            "title": "Software Engineer",
            "locationRestrictions": [],
            "timezoneRestrictions": [],
        },
        {
            "id": "country-conflict",
            "title": "Software Engineer",
            "locationRestrictions": ["US"],
            "timezoneRestrictions": [5.5],
        },
    ]})

    assert [job.location for job in jobs] == [
        "Remote", "Remote", "Remote", "US (Remote)",
    ]
    assert prefilter(jobs, {
        "include_titles": [r"."],
        "locations": ["india"],
        "allow_remote": True,
    }) == [jobs[0], jobs[2]]


def test_himalayas_fortnightly_salary_preserves_period():
    job = parse_himalayas({"jobs": [{
        "id": "salary-role",
        "title": "Software Engineer",
        "companyName": "CloudScale",
        "minSalary": 10000,
        "maxSalary": 12000,
        "salaryCurrency": "INR",
        "salaryPeriod": "FORTNIGHTLY",
    }]})[0]

    assert job.salary == "₹10,000 - ₹12,000/fortnight"
    assert extract_stipend(job.salary, None) == 26000.0


def test_himalayas_internship_filter_uses_provider_employment_type():
    intern, full_time = parse_himalayas({"jobs": [
        {
            "id": "intern",
            "title": "Software Engineer",
            "companyName": "CloudScale",
            "employmentType": "Intern",
        },
        {
            "id": "full-time",
            "title": "Software Engineer",
            "companyName": "CloudScale",
            "employmentType": "Full Time",
        },
    ]})

    assert prefilter([intern, full_time], {
        "include_titles": [r"."],
        "internship_only": True,
    }) == [intern]


def test_parse_arbeitnow():
    body = {
        "data": [
            {
                "slug": "sec-intern-berlin",
                "company_name": "EuroSec",
                "title": "Security Intern",
                "location": "Berlin",
                "remote": True,
                "url": "https://arbeitnow.com/jobs/sec-intern-berlin",
                "description": "<p>AppSec</p>",
                "created_at": 1732060800,
                "salary": "€2,500/mo",
            },
            {
                "slug": "backend-blr",
                "company": "FallbackCo",
                "title": "Backend Engineer",
                "location": "Bangalore",
                "remote": False,
                "url": "https://arbeitnow.com/jobs/backend-blr",
                "description": "Python",
            },
        ]
    }
    jobs = parse_arbeitnow(body)
    assert len(jobs) == 2

    assert jobs[0].job_id == "arbeitnow:sec-intern-berlin"
    assert jobs[0].ats == "arbeitnow"
    assert jobs[0].company == "EuroSec"
    assert jobs[0].location == "Berlin (Remote)"
    assert jobs[0].posted_at == "2024-11-20"
    assert jobs[0].salary == "€2,500/mo"

    assert jobs[1].job_id == "arbeitnow:backend-blr"
    assert jobs[1].company == "FallbackCo"
    assert jobs[1].location == "Bangalore"
    assert jobs[1].salary is None


# --------------------------------------------------------- fetch_configured ---

def test_fetch_configured_merges(monkeypatch):
    seen_ats_slugs = []

    def fake_fetch_all(companies_iter, warnings=None):
        out = []
        for c in companies_iter:
            seen_ats_slugs.append((c["ats"], c["slug"]))
            out.append(Job(
                job_id=f"{c['ats']}:{c['slug']}:1",
                ats=c["ats"],
                company=c["name"],
                title="Security Intern",
                location="Bangalore",
                url=f"https://example.invalid/{c['slug']}",
                description="Python",
            ))
        return out

    monkeypatch.setattr(fetch, "fetch_all", fake_fetch_all)

    def fake_session_get(self, url, **kwargs):
        if "remotive.com" in url:
            return _mk_response(200, {"jobs": [{"id": "r1", "title": "Sec"}]})
        if "himalayas.app" in url:
            return _mk_response(200, {"jobs": [{"id": "h1", "title": "Eng"}]})
        if "arbeitnow.com" in url:
            return _mk_response(200, {"data": [{"slug": "a1", "title": "Dev"}]})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(fetch.requests.Session, "get", fake_session_get)

    companies = [
        {"name": "GH Co", "ats": "greenhouse", "slug": "ghco"},
        {"name": "WK Co", "ats": "workable", "slug": "wkco"},
        {"name": "SR Co", "ats": "smartrecruiters", "slug": "srco"},
        {"name": "RE Co", "ats": "recruitee", "slug": "reco"},
    ]
    cfg = {
        "sources": {
            "use_companies_file": True,
            "extra_ats": {"workable": True, "smartrecruiters": True, "recruitee": False},
            "feeds": {"remotive": True, "himalayas": True, "arbeitnow": True},
        },
    }

    jobs, counts = fetch_configured(cfg, companies)

    assert seen_ats_slugs == [("greenhouse", "ghco"), ("workable", "wkco"), ("smartrecruiters", "srco")]
    assert [j.job_id for j in jobs] == [
        "greenhouse:ghco:1",
        "workable:wkco:1",
        "smartrecruiters:srco:1",
        "remotive:r1",
        "himalayas:h1",
        "arbeitnow:a1",
    ]
    assert counts["ats_boards"] == 3
    assert counts["remotive"] == 1
    assert counts["himalayas"] == 1
    assert counts["arbeitnow"] == 1
    assert counts["warnings"] == []


def test_fetch_configured_selective_disable_and_exception_isolation(monkeypatch):
    monkeypatch.setattr(fetch, "fetch_all", lambda cs: (_ for _ in ()).throw(AssertionError("ATS disabled")))
    monkeypatch.setattr(fetch, "fetch_remotive", Mock(side_effect=RuntimeError("unexpected feed crash")))
    monkeypatch.setattr(fetch, "fetch_himalayas", lambda s, warnings=None: [
        Job("himalayas:1", "himalayas", "Co", "Intern", "Remote", "https://h.test/1", "Desc")
    ])

    cfg = {
        "sources": {
            "use_companies_file": False,
            "extra_ats": {"workable": False, "smartrecruiters": False, "recruitee": False},
            "feeds": {"remotive": True, "himalayas": True, "arbeitnow": False},
        }
    }
    jobs, counts = fetch_configured(cfg, [{"name": "GH", "ats": "greenhouse", "slug": "gh"}])

    assert [j.job_id for j in jobs] == ["himalayas:1"]
    assert "ats_boards" not in counts
    assert "arbeitnow" not in counts
    assert counts["remotive"] == 0
    assert counts["himalayas"] == 1
    assert any("remotive -> RuntimeError" in w for w in counts["warnings"])


def test_malformed_ats_entries_are_skipped_without_blocking_valid_boards(monkeypatch):
    seen = []

    def fake_fetch_all(companies, warnings=None):
        seen.extend(companies)
        return []

    monkeypatch.setattr(fetch, "fetch_all", fake_fetch_all)

    jobs, _ = fetch_configured({
        "sources": {
            "use_companies_file": True,
            "feeds": {},
            "search_apis": {},
        },
    }, [
        {"name": "Bad", "ats": [], "slug": "bad"},
        {"name": [], "ats": "greenhouse", "slug": "fallback-name"},
        {"name": "Good", "ats": "greenhouse", "slug": "good"},
    ])

    assert jobs == []
    assert seen == [
        {"name": "fallback-name", "ats": "greenhouse", "slug": "fallback-name"},
        {"name": "Good", "ats": "greenhouse", "slug": "good"},
    ]


def test_fetch_all_skips_non_string_ats_values():
    assert fetch_all([
        {"name": "Bad", "ats": [], "slug": "bad"},
        {"name": "Also Bad", "ats": {}, "slug": "also-bad"},
    ]) == []


def test_fetch_all_uses_slug_for_malformed_company_name(monkeypatch):
    seen = []

    def fake_fetch_board(ats, slug, company=None, session=None, warnings=None):
        seen.append((slug, company))
        return []

    monkeypatch.setattr(fetch, "fetch_board", fake_fetch_board)

    assert fetch_all([
        {"name": {"not": "a string"}, "ats": "greenhouse", "slug": "safe-slug"},
    ], max_workers=1) == []
    assert seen == [("safe-slug", "safe-slug")]


def test_fetch_all_result_order_prefers_description_before_stable_tiebreaker(monkeypatch):
    from jobhunt.prefilter import dedupe_jobs
    from threading import Event

    sparse = Job(
        "greenhouse:acme:1", "greenhouse", "Acme", "Security Engineer",
        "Bangalore", "https://jobs.example/sparse", "",
    )
    detailed = Job(
        "lever:acme:2", "lever", "Acme", "Security Engineer",
        "Bangalore", "https://jobs.example/detailed", "Detailed description",
    )

    sparse_returned = Event()

    def fake_fetch_board(ats, slug, company=None, session=None, warnings=None):
        if ats == "greenhouse":
            sparse_returned.set()
            return [sparse]
        assert sparse_returned.wait(timeout=2)
        return [detailed]

    monkeypatch.setattr(fetch, "fetch_board", fake_fetch_board)

    def collect_in_completion_order(futures):
        futures = list(futures)
        for future in futures:
            future.result(timeout=2)
            yield future

    monkeypatch.setattr(
        fetch.concurrent.futures, "as_completed", collect_in_completion_order,
    )
    jobs = fetch_all([
        {"name": "Acme", "ats": "greenhouse", "slug": "acme"},
        {"name": "Acme", "ats": "lever", "slug": "acme"},
    ], max_workers=2)

    assert dedupe_jobs(jobs, {}) == [detailed]


def test_fetch_all_equal_quality_duplicates_use_stable_id_tiebreaker(monkeypatch):
    from jobhunt.prefilter import dedupe_jobs
    from threading import Event

    higher_id_job = Job(
        "greenhouse:acme:99", "greenhouse", "Acme", "Security Engineer",
        "Bangalore", "https://jobs.example/higher", "Same description",
    )
    lower_id_job = Job(
        "lever:acme:1", "lever", "Acme", "Security Engineer",
        "Bangalore", "https://jobs.example/lower", "Same description",
    )
    higher_returned = Event()

    def fake_fetch_board(ats, slug, company=None, session=None, warnings=None):
        if ats == "greenhouse":
            higher_returned.set()
            return [higher_id_job]
        assert higher_returned.wait(timeout=2)
        return [lower_id_job]

    monkeypatch.setattr(fetch, "fetch_board", fake_fetch_board)

    def collect_higher_id_first(futures):
        futures = list(futures)
        for future in (futures[1], futures[0]):
            future.result(timeout=2)
            yield future

    monkeypatch.setattr(
        fetch.concurrent.futures, "as_completed", collect_higher_id_first,
    )
    jobs = fetch_all([
        {"name": "Lower", "ats": "lever", "slug": "lower"},
        {"name": "Higher", "ats": "greenhouse", "slug": "higher"},
    ], max_workers=2)

    assert dedupe_jobs(jobs, {}) == [higher_id_job]


def test_arbeitnow_pagination_keeps_partial_jobs_and_reports_later_failure():
    session = Mock()
    session.get.side_effect = [
        _mk_response(200, {
            "data": [{"slug": "first", "title": "Security Intern"}],
            "links": {"next": "https://www.arbeitnow.com/api/job-board-api?page=2"},
            "meta": {"last_page": 2},
        }),
        _mk_response(503, {}),
    ]
    warnings = []

    jobs = fetch_arbeitnow(session, warnings=warnings, max_pages=3)

    assert [job.job_id for job in jobs] == ["arbeitnow:first"]
    assert [call.args[0] for call in session.get.call_args_list] == [
        "https://www.arbeitnow.com/api/job-board-api",
        "https://www.arbeitnow.com/api/job-board-api?page=2",
    ]
    assert warnings == ["Arbeitnow page 2 -> HTTP 503"]


def test_arbeitnow_http_200_empty_search_is_not_a_failure():
    session = Mock()
    session.get.return_value = _mk_response(200, {"data": [], "links": {"next": None}})
    warnings = []

    assert fetch_arbeitnow(session, warnings=warnings) == []
    assert warnings == []


@pytest.mark.parametrize(("body", "expected_warnings"), [
    ({"jobs": []}, []),
    ({"unexpected": []}, ["Remotive -> invalid response envelope"]),
])
def test_remotive_validates_response_envelope(body, expected_warnings):
    session = Mock()
    session.get.return_value = _mk_response(200, body)
    warnings = []

    assert fetch_remotive(session, warnings=warnings) == []
    assert warnings == expected_warnings


def test_invalid_feed_envelope_marks_search_incomplete():
    counts = {"warnings": ["Remotive -> invalid response envelope"]}
    assert digest.has_http_failure(counts)


@pytest.mark.parametrize("exception_name", ["Timeout", "ReadTimeout"])
def test_bare_and_qualified_timeout_warnings_mark_search_incomplete(exception_name):
    counts = {"warnings": [f"himalayas -> {exception_name}"]}

    assert digest.has_http_failure(counts)


def test_partial_results_with_transport_warning_mark_digest_incomplete():
    job = Job(
        "himalayas:1", "himalayas", "Acme", "Security Engineer",
        "Remote", "https://jobs.example/1", "Security platform work",
    )

    subject, body = digest.build(
        [job], 1, 1, {}, source_counts={
            "himalayas": 1,
            "warnings": ["Himalayas page 2 -> ReadTimeout"],
        },
    )

    assert subject.startswith("Search incomplete")
    assert "source failures may have hidden postings" in body


def test_fetch_configured_http_warning_triggers_digest_outage_status(monkeypatch):
    get = Mock(return_value=_mk_response(503, {}))
    monkeypatch.setattr(fetch.requests, "get", get)
    monkeypatch.setattr(fetch.time, "sleep", Mock())

    jobs, counts = fetch_configured(
        {"sources": {"use_companies_file": True}},
        [{"name": "Acme", "ats": "greenhouse", "slug": "acme"}],
    )

    assert jobs == []
    assert counts["warnings"] == ["greenhouse/acme -> HTTP 503"]
    assert get.call_count == fetch.GET_RETRY_ATTEMPTS
    assert digest.has_http_failure(counts)
    subject, _ = digest.build([], 0, 0, {}, source_counts=counts)
    assert subject.startswith("Search incomplete")


def test_hydrate_missing_descriptions_populates_only_empty_smartrecruiters_jobs():
    sr_empty = Job(
        "smartrecruiters:coface:744000156467709", "smartrecruiters", "Coface",
        "Software Engineer", "Bengaluru, India", "https://jobs.smartrecruiters.com/coface/744000156467709", "",
    )
    sr_filled = Job(
        "smartrecruiters:coface:1", "smartrecruiters", "Coface",
        "Already Filled", "Bengaluru, India", "https://jobs.smartrecruiters.com/coface/1", "Existing JD",
    )
    gh_empty = Job(
        "greenhouse:acme:2", "greenhouse", "Acme",
        "Engineer", "Bengaluru, India", "https://boards.greenhouse.io/acme/jobs/2", "",
    )
    detail_response = _mk_response(200, {
        "jobAd": {"sections": {"qualifications": {"text": "<p>Python and SQL required.</p>"}}},
        "salary": "₹10 LPA",
        "applyUrl": "https://apply.example/coface/1",
    })
    session = Mock(get=Mock(return_value=detail_response))
    warnings = []

    fetch.hydrate_missing_descriptions([sr_empty, sr_filled, gh_empty], session=session, warnings=warnings)

    assert session.get.call_count == 1
    assert session.get.call_args.args[0] == (
        "https://api.smartrecruiters.com/v1/companies/coface/postings/744000156467709"
    )
    assert sr_empty.description == "Python and SQL required."
    assert sr_empty.salary == "₹10 LPA"
    assert sr_empty.url == "https://apply.example/coface/1"
    assert sr_filled.description == "Existing JD"
    assert warnings == []


def test_parse_rippling():
    list_body = [
        {
            "uuid": "a624a5b9-0001",
            "name": "Software Engineering Intern",
            "url": "https://ats.rippling.com/enterpret-careers/jobs/a624a5b9-0001",
            "workLocation": {"label": "Bangalore, India", "id": "Bangalore, India"},
        },
        {
            "uuid": "skip-unlisted",
            "name": "Secret Role",
            "unlistedFromSearch": True,
        },
        {"name": "Missing Id"},
    ]
    detail_wrapped = {
        "jobs": [
            {
                "uuid": "a624a5b9-0002",
                "name": "Machine Learning Intern",
                "description": {
                    "company": "<p>About Enterpret.</p>",
                    "role": "<p>Build ML pipelines.</p>",
                },
                "workLocations": ["Bangalore, India"],
                "employmentType": {"label": "TEMP", "id": "Temporary / Intern"},
                "createdOn": "2026-12-22T05:01:47.284000-08:00",
                "payRangeDetails": [{"rangeStart": 40000, "rangeEnd": 60000, "currency": "INR", "frequency": "MONTH"}],
            }
        ]
    }

    jobs = parse_rippling("enterpret-careers", "Enterpret", list_body)
    assert len(jobs) == 1
    j0 = jobs[0]
    assert j0.job_id == "rippling:enterpret-careers:a624a5b9-0001"
    assert j0.ats == "rippling"
    assert j0.company == "Enterpret"
    assert j0.title == "Software Engineering Intern"
    assert j0.location == "Bangalore, India"
    assert j0.url == "https://ats.rippling.com/enterpret-careers/jobs/a624a5b9-0001"
    assert j0.description == ""

    detailed = parse_rippling("enterpret-careers", "Enterpret", detail_wrapped)
    assert len(detailed) == 1
    j1 = detailed[0]
    assert j1.description == "Build ML pipelines.\n\nAbout Enterpret."
    assert j1.posted_at == "2026-12-22T05:01:47.284000-08:00"
    assert j1.employment_type == "Temporary / Intern"
    assert j1.salary == "₹40,000 - ₹60,000/mo"
    assert j1.url == "https://ats.rippling.com/enterpret-careers/jobs/a624a5b9-0002"


def test_fetch_rippling_board_hydrates_details_and_validates_envelope():
    list_resp = _mk_response(200, [
        {
            "uuid": "job-1",
            "name": "Software Engineering Intern",
            "url": "https://ats.rippling.com/enterpret-careers/jobs/job-1",
            "workLocation": {"label": "Bangalore, India"},
        },
        {
            "uuid": "job-2",
            "name": "ML Intern",
            "url": "https://ats.rippling.com/enterpret-careers/jobs/job-2",
            "workLocation": {"label": "Bangalore, India"},
        },
    ])
    detail_ok = _mk_response(200, {
        "uuid": "job-1",
        "name": "Software Engineering Intern",
        "description": {"role": "<p>Backend APIs in Python.</p>", "company": "<p>Customer intelligence.</p>"},
        "workLocations": ["Bangalore, India"],
        "employmentType": {"label": "TEMP", "id": "Temporary / Intern"},
        "createdOn": "2026-12-22T05:01:47.284000-08:00",
        "url": "https://ats.rippling.com/enterpret-careers/jobs/job-1",
    })
    detail_404 = _mk_response(404, {})

    def fake_get(url, headers=None, timeout=None, allow_redirects=True):
        if url == "https://api.rippling.com/platform/api/ats/v1/board/enterpret-careers/jobs":
            return list_resp
        if url == "https://api.rippling.com/platform/api/ats/v1/board/enterpret-careers/jobs/job-1":
            assert allow_redirects is False
            return detail_ok
        if url == "https://api.rippling.com/platform/api/ats/v1/board/enterpret-careers/jobs/job-2":
            assert allow_redirects is False
            return detail_404
        raise AssertionError(f"Unexpected URL: {url}")

    session = Mock(get=Mock(side_effect=fake_get))
    warnings: list[str] = []
    jobs = fetch_board("rippling", "enterpret-careers", "Enterpret", session=session, warnings=warnings)

    assert len(jobs) == 2
    assert jobs[0].description == "Backend APIs in Python.\n\nCustomer intelligence."
    assert jobs[0].posted_at == "2026-12-22T05:01:47.284000-08:00"
    assert jobs[0].employment_type == "Temporary / Intern"
    assert warnings == ["rippling/enterpret-careers/job-2 details -> HTTP 404"]

    bad_session = Mock(get=Mock(return_value=_mk_response(200, {"error": "not a list"})))
    bad_warnings: list[str] = []
    assert fetch_board("rippling", "bad", "Bad", session=bad_session, warnings=bad_warnings) == []
    assert bad_warnings == ["rippling/bad -> invalid response envelope"]


def test_hydrate_missing_descriptions_supports_rippling_and_extra_ats_toggle(monkeypatch):
    rp_empty = Job(
        "rippling:enterpret-careers:job-99", "rippling", "Enterpret",
        "Backend Intern", "Bangalore, India", "https://ats.rippling.com/enterpret-careers/jobs/job-99", "",
    )
    detail_resp = _mk_response(200, {
        "description": {"role": "<p>Build distributed backend services.</p>"},
        "createdOn": "2026-12-25T10:00:00Z",
        "url": "https://ats.rippling.com/enterpret-careers/jobs/job-99",
    })
    session = Mock(get=Mock(return_value=detail_resp))
    warnings: list[str] = []

    fetch.hydrate_missing_descriptions([rp_empty], session=session, warnings=warnings)

    assert rp_empty.description == "Build distributed backend services."
    assert rp_empty.posted_at == "2026-12-25T10:00:00Z"
    assert warnings == []

    assert "rippling" in fetch.enabled_ats({
        "use_companies_file": False,
        "extra_ats": {"rippling": True},
    })
    assert "rippling" not in fetch.enabled_ats({
        "use_companies_file": True,
        "extra_ats": {"rippling": False},
    })


def test_fetch_board_emits_non_json_warning_and_fetch_configured_tracks_ats_health(monkeypatch):
    bad_json_resp = Mock(status_code=200, json=Mock(side_effect=ValueError("not json")), close=Mock())
    session = Mock(get=Mock(return_value=bad_json_resp))
    warnings: list[str] = []

    assert fetch_board("recruitee", "stale", "StaleCo", session=session, warnings=warnings) == []
    assert warnings == ["recruitee/stale -> non-JSON response (HTTP 200)"]

    def fake_fetch_all(companies, warnings=None):
        if warnings is not None:
            warnings.append("greenhouse/dead -> HTTP 404")
        return [
            Job("greenhouse:live:1", "greenhouse", "LiveCo", "SWE Intern", "Bengaluru", "https://example.invalid/1", "desc")
        ]

    monkeypatch.setattr(fetch, "fetch_all", fake_fetch_all)
    _, counts = fetch_configured(
        {"sources": {"use_companies_file": True, "feeds": {}}},
        [
            {"name": "LiveCo", "ats": "greenhouse", "slug": "live"},
            {"name": "DeadCo", "ats": "greenhouse", "slug": "dead"},
        ],
    )
    assert counts["ats_health"] == {
        "configured": 2,
        "succeeded": 1,
        "failed": 1,
        "by_ats": {"greenhouse": {"configured": 2, "succeeded": 1, "failed": 1, "jobs": 1}},
    }


def test_probe_company_boards_discovers_moved_ats():
    def fake_get(url, headers=None, timeout=None, allow_redirects=True):
        if url == "https://boards-api.greenhouse.io/v1/boards/enterpret/jobs?content=true":
            return _mk_response(404, {})
        if url == "https://api.rippling.com/platform/api/ats/v1/board/enterpret-careers/jobs":
            return _mk_response(200, [
                {"uuid": "id-1", "name": "SWE Intern", "url": "https://ats.rippling.com/enterpret-careers/jobs/id-1"}
            ])
        if url == "https://api.rippling.com/platform/api/ats/v1/board/enterpret-careers/jobs/id-1":
            return _mk_response(200, {
                "description": {"role": "<p>Build backend systems.</p>"},
                "createdOn": "2026-12-22T05:01:47Z",
            })
        return _mk_response(404, {})

    session = Mock(get=Mock(side_effect=fake_get))
    results = fetch.probe_company_boards(
        [{"ats": "greenhouse", "slug": "enterpret", "name": "Enterpret"}],
        session=session,
        discover=True,
    )

    assert len(results) == 1
    assert results[0]["warnings"] == ["greenhouse/enterpret -> HTTP 404"]
    assert results[0]["suggestions"] == [{"ats": "rippling", "slug": "enterpret-careers", "jobs": 1}]
