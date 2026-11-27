"""Zero-network tests for expanded ATS, public feed, and aggregator job sources."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import fetch
from jobhunt.fetch import (
    ENDPOINTS,
    UA,
    Job,
    fetch_adzuna,
    fetch_all,
    fetch_arbeitnow,
    fetch_board,
    fetch_configured,
    fetch_himalayas,
    fetch_jsearch,
    fetch_remotive,
    fetch_serpapi,
    parse_adzuna,
    parse_arbeitnow,
    parse_himalayas,
    parse_jsearch,
    parse_recruitee,
    parse_remotive,
    parse_serpapi,
    parse_smartrecruiters,
    parse_workable,
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Clear API env vars and block any accidental HTTP request."""
    for key in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "JSEARCH_API_KEY", "SERPAPI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    blocked = Mock(side_effect=AssertionError("Unexpected network call"))
    monkeypatch.setattr(fetch.requests, "get", blocked)
    monkeypatch.setattr(fetch.requests.Session, "get", blocked)
    return blocked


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


@pytest.mark.parametrize("predicted,expect_salary", [
    (False, "₹450,000 - ₹650,000/yr"),
    (0, "₹450,000 - ₹650,000/yr"),
    ("0", "₹450,000 - ₹650,000/yr"),
    ("false", "₹450,000 - ₹650,000/yr"),
    ("no", "₹450,000 - ₹650,000/yr"),
    (None, "₹450,000 - ₹650,000/yr"),
    (True, None),
    (1, None),
    ("1", None),
    ("true", None),
    ("yes", None),
])
def test_parse_adzuna(predicted, expect_salary):
    body = {
        "results": [
            {
                "id": "az-9001",
                "title": "<strong>Software</strong> Engineer",
                "company": {"display_name": "FinTech India"},
                "location": {"display_name": "Bangalore, Karnataka", "area": ["India", "Karnataka", "Bangalore"]},
                "salary_min": 450000,
                "salary_max": 650000,
                "salary_is_predicted": predicted,
                "redirect_url": "https://adzuna.in/land/ad/9001",
                "description": "<p>Python &amp; SQL</p>",
                "created": "2026-11-22T09:15:00Z",
            }
        ]
    }
    jobs = parse_adzuna(body, country="in")
    assert len(jobs) == 1
    j = jobs[0]
    assert j.job_id == "adzuna:in:az-9001"
    assert j.ats == "adzuna"
    assert j.company == "FinTech India"
    assert j.title == "Software Engineer"
    assert j.location == "Bangalore, Karnataka"
    assert j.url == "https://adzuna.in/land/ad/9001"
    assert j.description == "Python & SQL"
    assert j.posted_at == "2026-11-22T09:15:00Z"
    assert j.salary == expect_salary

    # Also check US currency mapping and location.area fallback.
    us_jobs = parse_adzuna(
        {
            "results": [
                {
                    "id": "us-1",
                    "title": "Engineer",
                    "company": "DirectCo",
                    "location": {"area": ["USA", "CA"]},
                    "salary_min": 100000,
                    "salary_max": 120000,
                    "salary_is_predicted": "0",
                    "url": "https://adzuna.com/1",
                }
            ]
        },
        country="us",
    )
    assert us_jobs[0].job_id == "adzuna:us:us-1"
    assert us_jobs[0].location == "USA, CA"
    assert us_jobs[0].salary == "$100,000 - $120,000/yr"


def test_parse_jsearch():
    body = {
        "data": [
            {
                "job_id": "js-1",
                "employer_name": "CloudDefense",
                "job_title": "Cybersecurity Intern",
                "job_city": "Bengaluru",
                "job_state": "Karnataka",
                "job_country": "IN",
                "job_is_remote": True,
                "job_apply_link": "https://apply.example/js-1",
                "job_description": "<p>OWASP &amp; Python</p>",
                "job_posted_at_datetime_utc": "2026-11-23T06:00:00.000Z",
                "job_min_salary": 30000,
                "job_max_salary": 45000,
                "job_salary_currency": "INR",
                "job_salary_period": "MONTH",
            },
            {
                "job_id": "js-2",
                "employer_name": "RemoteLab",
                "job_title": "SDE Intern",
                "job_is_remote": True,
                "job_google_link": "https://google.com/jobs/js-2",
                "job_description": "Go",
                "job_posted_at_timestamp": 1732060800,
                "job_min_salary": 600000,
                "job_salary_currency": "INR",
                "job_salary_period": "YEAR",
            },
        ]
    }
    jobs = parse_jsearch(body)
    assert len(jobs) == 2

    assert jobs[0].job_id == "jsearch:js-1"
    assert jobs[0].ats == "jsearch"
    assert jobs[0].location == "Bengaluru, Karnataka, India (Remote)"
    assert jobs[0].url == "https://apply.example/js-1"
    assert jobs[0].description == "OWASP & Python"
    assert jobs[0].posted_at == "2026-11-23T06:00:00.000Z"
    assert jobs[0].salary == "₹30,000 - ₹45,000/mo"

    assert jobs[1].job_id == "jsearch:js-2"
    assert jobs[1].location == "Remote"
    assert jobs[1].url == "https://google.com/jobs/js-2"
    assert jobs[1].posted_at == "2024-11-20"
    assert jobs[1].salary == "₹600,000/yr"


def test_parse_serpapi(monkeypatch):
    fixed_now = datetime(2026, 11, 27, 1, 30, 0, tzinfo=timezone.utc)

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz is None else fixed_now.astimezone(tz)

    monkeypatch.setattr(fetch, "datetime", FixedDateTime)

    body = {
        "jobs_results": [
            {
                "job_id": "sp-1",
                "company_name": "SecOps India",
                "title": "SOC Analyst L1",
                "location": "Bengaluru, Karnataka",
                "apply_options": [{"link": "https://apply.example/sp-1"}],
                "share_link": "https://share.example/sp-1",
                "description": "<p>SIEM monitoring</p>",
                "detected_extensions": {
                    "posted_at": "3 days ago",
                    "salary": "₹4.5 LPA",
                    "work_from_home": True,
                },
            },
            {
                "job_id": "sp-2",
                "company_name": "NetSec",
                "title": "Network Engineer",
                "location": "Bengaluru",
                "share_link": "https://share.example/sp-2",
                "detected_extensions": {"posted_at": "2 hours ago"},
            },
            {
                "job_id": "sp-3",
                "company_name": "AppCo",
                "title": "Developer",
                "location": "Bengaluru",
                "related_links": [{"link": "https://rel.example/sp-3"}],
                "detected_extensions": {"posted_at": "2 months ago"},
            },
            {
                "job_id": "sp-4",
                "company_name": "IsoCo",
                "title": "Intern",
                "location": "Bengaluru",
                "detected_extensions": {"posted_at": "2026-11-15"},
            },
            {
                "job_id": "sp-5",
                "company_name": "YestCo",
                "title": "Trainee",
                "location": "Bengaluru",
                "detected_extensions": {"posted_at": "yesterday"},
            },
            {
                "job_id": "sp-6",
                "company_name": "WeekCo",
                "title": "Trainee",
                "location": "Bengaluru",
                "detected_extensions": {"posted_at": "a week ago"},
            },
            {
                "job_id": "sp-7",
                "company_name": "BadDateCo",
                "title": "Trainee",
                "location": "Bengaluru",
                "detected_extensions": {"posted_at": "recently"},
            },
        ]
    }
    jobs = parse_serpapi(body)
    assert len(jobs) == 7

    assert jobs[0].job_id == "serpapi:sp-1"
    assert jobs[0].ats == "serpapi"
    assert jobs[0].location == "Bengaluru, Karnataka (Remote)"
    assert jobs[0].url == "https://apply.example/sp-1"
    assert jobs[0].description == "SIEM monitoring"
    assert jobs[0].posted_at == (fixed_now - timedelta(days=3)).strftime("%Y-%m-%d")
    assert jobs[0].salary == "₹4.5 LPA"

    # 2 hours ago from 01:30 UTC crosses midnight UTC -> previous UTC calendar day.
    assert jobs[1].url == "https://share.example/sp-2"
    assert jobs[1].posted_at == "2026-11-26"

    assert jobs[2].url == "https://rel.example/sp-3"
    assert jobs[2].posted_at == (fixed_now - timedelta(days=60)).strftime("%Y-%m-%d")
    assert jobs[3].posted_at == "2026-11-15"
    assert jobs[4].posted_at == "2026-11-26"
    assert jobs[5].posted_at == "2026-11-20"
    assert jobs[6].posted_at is None


@pytest.mark.parametrize("parser_call,bad_bodies", [
    (lambda b: parse_workable("s", "C", b), [None, [], {}, {"results": "bad"}, {"results": ["bad", {}]}]),
    (lambda b: parse_smartrecruiters("s", "C", b), [None, [], {}, {"content": "bad"}, {"content": ["bad", {}]}]),
    (lambda b: parse_recruitee("s", "C", b), [None, [], {}, {"offers": "bad"}, {"offers": ["bad", {}]}]),
    (parse_remotive, [None, [], {}, {"jobs": "bad"}, {"jobs": ["bad", {}]}]),
    (parse_himalayas, [None, [], {}, {"jobs": "bad"}, {"jobs": ["bad", {}]}]),
    (parse_arbeitnow, [None, [], {}, {"data": "bad"}, {"data": ["bad", {}]}]),
    (parse_adzuna, [None, [], {}, {"results": "bad"}, {"results": ["bad", {}]}]),
    (parse_jsearch, [None, [], {}, {"data": "bad"}, {"data": ["bad", {}]}]),
    (parse_serpapi, [None, [], {}, {"jobs_results": "bad"}, {"jobs_results": ["bad", {}]}]),
])
def test_parsers_handle_malformed_and_empty_payloads(parser_call, bad_bodies):
    for body in bad_bodies:
        assert parser_call(body) == []


# -------------------------------------------- ENDPOINTS, fetch_board, all ---

@pytest.mark.parametrize("ats,expected_url,parser_fn,body,expected_prefix", [
    (
        "workable",
        "https://apply.workable.com/api/v1/widget/accounts/acme?details=true",
        parse_workable,
        {"results": [{"shortcode": "SC1", "title": "Eng"}]},
        "workable:acme:SC1",
    ),
    (
        "smartrecruiters",
        "https://api.smartrecruiters.com/v1/companies/acme/postings",
        parse_smartrecruiters,
        {"content": [{"id": "SR1", "name": "Eng"}]},
        "smartrecruiters:acme:SR1",
    ),
    (
        "recruitee",
        "https://acme.recruitee.com/api/offers/",
        parse_recruitee,
        {"offers": [{"id": 99, "title": "Eng"}]},
        "recruitee:acme:99",
    ),
])
def test_endpoints_and_fetch_board_support_extra_ats(ats, expected_url, parser_fn, body, expected_prefix):
    assert ats in ENDPOINTS
    tpl, registered_parser = ENDPOINTS[ats]
    assert tpl.format(slug="acme") == expected_url
    assert registered_parser is parser_fn

    resp = _mk_response(200, body)
    session = Mock(get=Mock(return_value=resp))
    jobs = fetch_board(ats, "acme", "Acme Corp", session=session)
    assert len(jobs) == 1
    assert jobs[0].job_id == expected_prefix
    session.get.assert_called_once_with(expected_url, headers=UA, timeout=fetch.TIMEOUT)
    resp.close.assert_called_once()


def test_fetch_board_errors_and_unknown_ats():
    with pytest.raises(ValueError, match="unknown ATS"):
        fetch_board("unknown_ats", "acme")

    err_resp = _mk_response(503, {})
    sess_503 = Mock(get=Mock(return_value=err_resp))
    assert fetch_board("workable", "acme", session=sess_503) == []
    err_resp.close.assert_called_once()

    sess_exc = Mock(get=Mock(side_effect=requests.ConnectionError("offline")))
    assert fetch_board("recruitee", "acme", session=sess_exc) == []


def test_fetch_all_backward_compatible(monkeypatch):
    companies = [
        {"name": "A", "ats": "greenhouse", "slug": "a"},
        {"name": "B", "ats": "workable", "slug": "b"},
        {"name": "Invalid"},
    ]
    seen_calls = []

    def fake_get(url, headers=None, timeout=None):
        seen_calls.append(url)
        if "greenhouse" in url:
            return _mk_response(200, {"jobs": [{"id": 1, "title": "Eng"}]})
        return _mk_response(200, {"results": [{"shortcode": "W1", "title": "Sec"}]})

    monkeypatch.setattr(fetch.requests, "get", fake_get)
    monkeypatch.setattr(fetch.requests.Session, "get", lambda self, url, **kw: fake_get(url, **kw))

    seq = fetch_all(companies, max_workers=1)
    assert {j.job_id for j in seq} == {"greenhouse:a:1", "workable:b:W1"}

    par = fetch_all(companies, max_workers=2)
    assert {j.job_id for j in par} == {"greenhouse:a:1", "workable:b:W1"}
    assert len(seen_calls) == 4


# --------------------------------------------------------- feed & api skips ---

@pytest.mark.parametrize("fn,expected_url,body,expected_id", [
    (fetch_remotive, "https://remotive.com/api/remote-jobs", {"jobs": [{"id": 1, "title": "Eng"}]}, "remotive:1"),
    (fetch_himalayas, "https://himalayas.app/jobs/api?limit=100", {"jobs": [{"id": 2, "title": "Eng"}]}, "himalayas:2"),
    (fetch_arbeitnow, "https://www.arbeitnow.com/api/job-board-api", {"data": [{"slug": "s3", "title": "Eng"}]}, "arbeitnow:s3"),
])
def test_public_feed_fetchers_success_and_error(fn, expected_url, body, expected_id):
    resp_ok = _mk_response(200, body)
    sess_ok = Mock(get=Mock(return_value=resp_ok))
    warnings: list[str] = []
    got = fn(session=sess_ok, warnings=warnings)
    assert [j.job_id for j in got] == [expected_id]
    assert warnings == []
    sess_ok.get.assert_called_once_with(expected_url, headers=UA, timeout=fetch.TIMEOUT)
    resp_ok.close.assert_called_once()

    resp_bad = _mk_response(502, {})
    sess_bad = Mock(get=Mock(return_value=resp_bad))
    w_bad: list[str] = []
    assert fn(session=sess_bad, warnings=w_bad) == []
    assert len(w_bad) == 1 and "HTTP 502" in w_bad[0]
    resp_bad.close.assert_called_once()

    sess_exc = Mock(get=Mock(side_effect=requests.Timeout("https://host?secret=TOPSECRET")))
    w_exc: list[str] = []
    assert fn(session=sess_exc, warnings=w_exc) == []
    assert len(w_exc) == 1 and "Timeout" in w_exc[0]
    assert "TOPSECRET" not in w_exc[0]


def test_missing_api_key_skips(monkeypatch, no_network):
    session = Mock(get=no_network)

    # Adzuna: both missing, then partial missing (only ID set).
    w_az1: list[str] = []
    assert fetch_adzuna(["python intern"], {}, session=session, warnings=w_az1) == []
    assert len(w_az1) == 1 and "ADZUNA" in w_az1[0]

    monkeypatch.setenv("ADZUNA_APP_ID", "only-id")
    w_az2: list[str] = []
    assert fetch_adzuna(["python intern"], {}, session=session, warnings=w_az2) == []
    assert len(w_az2) == 1 and "ADZUNA" in w_az2[0]

    # JSearch missing key.
    w_js: list[str] = []
    assert fetch_jsearch(["python intern"], {}, session=session, warnings=w_js) == []
    assert len(w_js) == 1 and "JSEARCH_API_KEY" in w_js[0]

    # SerpAPI missing key.
    w_sp: list[str] = []
    assert fetch_serpapi(["python intern"], {}, session=session, warnings=w_sp) == []
    assert len(w_sp) == 1 and "SERPAPI_API_KEY" in w_sp[0]

    no_network.assert_not_called()


def test_empty_queries_with_keys_makes_no_http_calls(monkeypatch, no_network):
    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "key")
    monkeypatch.setenv("JSEARCH_API_KEY", "key")
    monkeypatch.setenv("SERPAPI_API_KEY", "key")
    session = Mock(get=no_network)
    w: list[str] = []
    assert fetch_adzuna([], {}, session=session, warnings=w) == []
    assert fetch_jsearch([], {}, session=session, warnings=w) == []
    assert fetch_serpapi([], {}, session=session, warnings=w) == []
    assert w == []
    no_network.assert_not_called()


@pytest.mark.parametrize("status", [429, 402, 401, 403])
def test_quota_exceeded_skips(monkeypatch, capsys, status):
    monkeypatch.setenv("ADZUNA_APP_ID", "SECRET_AZ_ID")
    monkeypatch.setenv("ADZUNA_APP_KEY", "SECRET_AZ_KEY")
    monkeypatch.setenv("JSEARCH_API_KEY", "SECRET_JS_KEY")
    monkeypatch.setenv("SERPAPI_API_KEY", "SECRET_SP_KEY")

    # Query 1 succeeds, Query 2 hits quota/auth error, Query 3 must be short-circuited.
    az_sess = Mock(get=Mock(side_effect=[
        _mk_response(200, {"results": [{"id": "1", "title": "Eng"}]}),
        _mk_response(status, {}),
        _mk_response(200, {"results": [{"id": "3", "title": "Should not run"}]}),
    ]))
    w_az: list[str] = []
    az_jobs = fetch_adzuna(
        ["q1", "q2", "q3"],
        {"sources": {"search_apis": {"adzuna": {"max_pages": 1, "results_per_page": 50}}}},
        session=az_sess,
        warnings=w_az,
    )
    assert [j.job_id for j in az_jobs] == ["adzuna:in:1"]
    assert az_sess.get.call_count == 2
    assert len(w_az) == 1 and f"HTTP {status}" in w_az[0]

    js_sess = Mock(get=Mock(side_effect=[
        _mk_response(200, {"data": [{"job_id": "j1", "job_title": "Eng"}]}),
        _mk_response(status, {}),
        _mk_response(200, {"data": [{"job_id": "j3", "job_title": "Should not run"}]}),
    ]))
    w_js: list[str] = []
    js_jobs = fetch_jsearch(["q1", "q2", "q3"], {}, session=js_sess, warnings=w_js)
    assert [j.job_id for j in js_jobs] == ["jsearch:j1"]
    assert js_sess.get.call_count == 2
    assert len(w_js) == 1 and f"HTTP {status}" in w_js[0]

    sp_sess = Mock(get=Mock(side_effect=[
        _mk_response(200, {"jobs_results": [{"job_id": "s1", "title": "Eng"}]}),
        _mk_response(status, {}),
        _mk_response(200, {"jobs_results": [{"job_id": "s3", "title": "Should not run"}]}),
    ]))
    w_sp: list[str] = []
    sp_jobs = fetch_serpapi(["q1", "q2", "q3"], {}, session=sp_sess, warnings=w_sp)
    assert [j.job_id for j in sp_jobs] == ["serpapi:s1"]
    assert sp_sess.get.call_count == 2
    assert len(w_sp) == 1 and f"HTTP {status}" in w_sp[0]

    # Immediate quota hit on first query returns [].
    az_first = Mock(get=Mock(return_value=_mk_response(status, {})))
    assert fetch_adzuna(["q1"], {}, session=az_first, warnings=[]) == []

    stdout = capsys.readouterr().out
    all_text = stdout + "\n" + "\n".join(w_az + w_js + w_sp)
    for secret in ("SECRET_AZ_ID", "SECRET_AZ_KEY", "SECRET_JS_KEY", "SECRET_SP_KEY"):
        assert secret not in all_text


def test_aggregator_non_quota_errors_continue_without_leaking_secrets(monkeypatch, capsys):
    monkeypatch.setenv("ADZUNA_APP_ID", "SECRET_ID")
    monkeypatch.setenv("ADZUNA_APP_KEY", "SECRET_KEY")
    monkeypatch.setenv("JSEARCH_API_KEY", "SECRET_JS")
    monkeypatch.setenv("SERPAPI_API_KEY", "SECRET_SP")

    az_sess = Mock(get=Mock(side_effect=[
        requests.ConnectionError("https://api.adzuna.com?app_key=SECRET_KEY"),
        _mk_response(200, {"results": [{"id": "ok1", "title": "Eng"}]}),
    ]))
    w_az: list[str] = []
    assert [j.job_id for j in fetch_adzuna(["q1", "q2"], {}, session=az_sess, warnings=w_az)] == ["adzuna:in:ok1"]
    assert len(w_az) == 1 and "ConnectionError" in w_az[0]

    js_sess = Mock(get=Mock(side_effect=[
        _mk_response(500, {}),
        _mk_response(200, {"data": [{"job_id": "ok2", "job_title": "Eng"}]}),
    ]))
    w_js: list[str] = []
    assert [j.job_id for j in fetch_jsearch(["q1", "q2"], {}, session=js_sess, warnings=w_js)] == ["jsearch:ok2"]
    assert len(w_js) == 1 and "HTTP 500" in w_js[0]

    sp_sess = Mock(get=Mock(side_effect=[
        requests.Timeout("https://serpapi.com/search?api_key=SECRET_SP"),
        _mk_response(200, {"jobs_results": [{"job_id": "ok3", "title": "Eng"}]}),
    ]))
    w_sp: list[str] = []
    assert [j.job_id for j in fetch_serpapi(["q1", "q2"], {}, session=sp_sess, warnings=w_sp)] == ["serpapi:ok3"]
    assert len(w_sp) == 1 and "Timeout" in w_sp[0]

    combined = capsys.readouterr().out + "\n" + "\n".join(w_az + w_js + w_sp)
    for secret in ("SECRET_ID", "SECRET_KEY", "SECRET_JS", "SECRET_SP"):
        assert secret not in combined


def test_aggregator_request_params_pagination_and_caps(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "az-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "az-key")
    monkeypatch.setenv("JSEARCH_API_KEY", "js-key")
    monkeypatch.setenv("SERPAPI_API_KEY", "sp-key")

    # Adzuna: page 1 full (2 == results_per_page) -> fetches page 2 -> stops on partial page; respects max_queries_per_run.
    az_sess = Mock(get=Mock(side_effect=[
        _mk_response(200, {"results": [{"id": "1"}, {"id": "2"}]}),
        _mk_response(200, {"results": [{"id": "3"}]}),
    ]))
    az_cfg = {
        "filters": {"max_age_days": 30},
        "sources": {"search_apis": {"adzuna": {
            "country": "in", "location": "Bangalore", "results_per_page": 2,
            "max_pages": 3, "max_queries_per_run": 1,
        }}},
    }
    az_jobs = fetch_adzuna(["q1", "q2"], az_cfg, session=az_sess)
    assert len(az_jobs) == 3
    assert az_sess.get.call_count == 2
    assert az_sess.get.call_args_list[0].args[0] == "https://api.adzuna.com/v1/api/jobs/in/search/1"
    assert az_sess.get.call_args_list[1].args[0] == "https://api.adzuna.com/v1/api/jobs/in/search/2"
    assert az_sess.get.call_args_list[0].kwargs["params"]["max_days_old"] == 30

    # JSearch: derives date_posted from filters.max_age_days when omitted, passes RapidAPI headers.
    js_sess = Mock(get=Mock(return_value=_mk_response(200, {"data": [{"job_id": "j1"}]})))
    fetch_jsearch(["q1", "q2"], {"filters": {"max_age_days": 7}, "sources": {"search_apis": {"jsearch": {"max_queries_per_run": 1}}}}, session=js_sess)
    assert js_sess.get.call_count == 1
    assert js_sess.get.call_args.kwargs["headers"]["X-RapidAPI-Key"] == "js-key"
    assert js_sess.get.call_args.kwargs["headers"]["X-RapidAPI-Host"] == "jsearch.p.rapidapi.com"
    assert js_sess.get.call_args.kwargs["params"]["date_posted"] == "week"

    # SerpAPI: passes engine=google_jobs, gl, hl, api_key.
    sp_sess = Mock(get=Mock(return_value=_mk_response(200, {"jobs_results": [{"job_id": "s1"}]})))
    fetch_serpapi(["q1"], {"sources": {"search_apis": {"serpapi": {"gl": "in", "hl": "en"}}}}, session=sp_sess)
    assert sp_sess.get.call_args.args[0] == "https://serpapi.com/search"
    assert sp_sess.get.call_args.kwargs["params"] == {
        "engine": "google_jobs",
        "q": "q1",
        "gl": "in",
        "hl": "en",
        "api_key": "sp-key",
    }


# --------------------------------------------------------- fetch_configured ---

def test_fetch_configured_merges(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "az-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "az-key")
    monkeypatch.setenv("JSEARCH_API_KEY", "js-key")
    # Leave SERPAPI_API_KEY unset while serpapi is enabled to verify warning propagation.

    seen_ats_slugs = []

    def fake_fetch_all(companies_iter):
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
        if "api.adzuna.com" in url:
            return _mk_response(200, {"results": [{"id": "az1", "title": "SDE"}]})
        if "jsearch.p.rapidapi.com" in url:
            return _mk_response(200, {"data": [{"job_id": "js1", "job_title": "Intern"}]})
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
            "search_apis": {
                "adzuna": {"enabled": True, "max_pages": 1},
                "jsearch": {"enabled": True},
                "serpapi": {"enabled": True},
            },
        },
        "search_queries": ["security intern Bangalore"],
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
        "adzuna:in:az1",
        "jsearch:js1",
    ]
    assert counts["ats_boards"] == 3
    assert counts["remotive"] == 1
    assert counts["himalayas"] == 1
    assert counts["arbeitnow"] == 1
    assert counts["adzuna"] == 1
    assert counts["jsearch"] == 1
    assert counts["serpapi"] == 0
    assert any("SERPAPI_API_KEY" in w for w in counts["warnings"])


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
            "search_apis": {"adzuna": {"enabled": False}, "jsearch": {"enabled": False}, "serpapi": {"enabled": False}},
        }
    }
    jobs, counts = fetch_configured(cfg, [{"name": "GH", "ats": "greenhouse", "slug": "gh"}])

    assert [j.job_id for j in jobs] == ["himalayas:1"]
    assert "ats_boards" not in counts
    assert "arbeitnow" not in counts
    assert "adzuna" not in counts
    assert counts["remotive"] == 0
    assert counts["himalayas"] == 1
    assert any("remotive -> RuntimeError" in w for w in counts["warnings"])
