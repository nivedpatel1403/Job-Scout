"""Parsers + prefilter, run against the fixtures in their native ATS shapes.

No network, no API key. This is the suite that catches the two bugs that cost
me an evening each: Lever's epoch-milliseconds timestamps, and a bare `sde`
regex that silently matches nothing.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import mock
from jobhunt.fetch import Job, parse_ashby, parse_greenhouse, parse_lever, strip_html
from jobhunt.mock import fetch_all_mock
from jobhunt.prefilter import prefilter

CONFIG = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml")
                        .read_text(encoding="utf-8"))
FILTERS = CONFIG["filters"]


# ------------------------------------------------------------- strip_html ---

def test_strip_html_unescapes_twice():
    """Greenhouse ships HTML-entity-escaped HTML: unescape, strip, unescape."""
    raw = "&lt;p&gt;Go &amp;amp; Java&lt;/p&gt;"
    assert strip_html(raw) == "Go & Java"


def test_strip_html_turns_block_tags_into_newlines():
    out = strip_html("<p>One</p><p>Two</p><ul><li>a</li><li>b</li></ul>")
    assert "One" in out and "Two" in out and "a" in out and "b" in out
    assert "<" not in out


def test_strip_html_handles_none_and_empty():
    assert strip_html(None) == ""
    assert strip_html("") == ""


def test_job_positional_score_slot_is_unchanged():
    job = Job(
        "test:1", "test", "Acme", "Security Intern", "Remote",
        "https://example.invalid/1", "Security work", None, None, 7.5,
    )

    assert job.score == 7.5
    assert job.employment_type is None


# ---------------------------------------------------------------- parsers ---

def test_greenhouse_maps_every_field():
    jobs = parse_greenhouse("acme-edge", "Acme Edge", mock.GREENHOUSE["acme-edge"])
    j = next(j for j in jobs if j.title.startswith("Software Engineer II"))
    assert j.job_id == "greenhouse:acme-edge:5501001"
    assert j.ats == "greenhouse"
    assert j.company == "Acme Edge"
    assert j.location == "Bangalore, India"
    assert j.url.startswith("https://boards.greenhouse.io/")
    assert "distributed services" in j.description


def test_lever_concatenates_description_lists_and_additional():
    """The requirements live in lists[], not descriptionPlain. Drop the
    concatenation and every Lever job looks unqualified."""
    jobs = parse_lever("quantstack", "QuantStack", mock.LEVER["quantstack"])
    j = next(j for j in jobs if j.title == "Backend Engineer (Go)")
    assert "market data pipeline" in j.description      # descriptionPlain
    assert "Requirements" in j.description              # lists[].text
    assert "2-5 years backend experience" in j.description  # lists[].content
    assert "No take-home" in j.description              # additionalPlain


def test_lever_commitment_is_employment_type_and_salary_uses_its_own_field():
    jobs = parse_lever("acme", "Acme", [{
        "id": "role-1",
        "text": "Software Engineer Intern",
        "categories": {"commitment": "Full-time", "location": "Remote"},
        "salary": "$120,000/year",
    }, {
        "id": "role-2",
        "text": "Security Intern",
        "categories": {},
        "salary": "₹30,000/month",
    }])

    assert jobs[0].employment_type == "Full-time"
    assert jobs[0].salary == "$120,000/year"
    assert jobs[1].employment_type is None
    assert jobs[1].title == "Security Intern"
    assert jobs[1].salary == "₹30,000/month"


def test_lever_formats_salary_range_and_uses_description_fallbacks():
    jobs = parse_lever("acme", "Acme", [{
        "id": "range",
        "text": "Software Engineer Intern",
        "categories": {"commitment": "Full-time"},
        "salaryRange": {
            "min": 80000,
            "max": 120000,
            "currency": "USD",
            "interval": "YEAR",
        },
        "salaryDescriptionPlain": "Plain salary fallback",
        "salaryDescription": "<p>HTML fallback</p>",
    }, {
        "id": "plain",
        "text": "Security Intern",
        "salaryDescriptionPlain": "Plain salary fallback",
        "salaryDescription": "<p>HTML fallback</p>",
    }, {
        "id": "html",
        "text": "Security Analyst",
        "salaryDescription": "<p>HTML fallback</p>",
    }])

    assert jobs[0].salary == "$80,000 - $120,000/yr"
    assert jobs[0].employment_type == "Full-time"
    assert jobs[1].salary == "Plain salary fallback"
    assert jobs[2].salary == "HTML fallback"


def test_lever_createdAt_is_epoch_milliseconds():
    """1.7e12 is milliseconds. Reading it as seconds dates the post to 1970
    and the freshness filter eats the whole board without a word."""
    two_days_ago = (datetime.now(timezone.utc) - timedelta(days=2)).date()
    jobs = parse_lever("quantstack", "QuantStack", mock.LEVER["quantstack"])
    j = next(j for j in jobs if j.title == "Backend Engineer (Go)")
    assert j.posted_at.startswith(two_days_ago.isoformat() + "T")


def test_lever_createdAt_preserves_time_for_freshness_filter():
    posted_at = datetime.now(timezone.utc) - timedelta(days=29, hours=12)
    jobs = parse_lever("acme", "Acme", [{
        "id": "recent",
        "text": "Security Intern",
        "createdAt": int(posted_at.timestamp() * 1000),
    }])
    assert jobs[0].posted_at == posted_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert prefilter(jobs, {"max_age_days": 30}) == jobs


def test_ashby_skips_unlisted_drafts():
    jobs = parse_ashby("helioscale", "Helioscale", mock.ASHBY["helioscale"])
    assert all("unlisted" not in j.url for j in jobs)
    assert len(jobs) == 2   # 3 postings, one isListed: false


def test_ashby_reads_compensation_and_html_fallback():
    jobs = parse_ashby("helioscale", "Helioscale", mock.ASHBY["helioscale"])
    networking = next(j for j in jobs if j.title == "Software Engineer, Networking")
    assert networking.salary == "₹32L – ₹48L"
    ds = next(j for j in jobs if j.title == "Data Scientist, Growth")
    assert "Causal inference" in ds.description   # descriptionHtml fallback


def test_ashby_uses_job_url_when_public_posting_has_no_id():
    jobs = parse_ashby("acme", "Acme", {"jobs": [{
        "title": "Security Engineer",
        "jobUrl": "https://jobs.ashbyhq.com/acme/security-engineer",
    }, {
        "title": "Security Analyst",
        "jobUrl": "https://jobs.ashbyhq.com/acme/security-analyst",
    }]})

    assert [job.job_id for job in jobs] == [
        "ashby:acme:https://jobs.ashbyhq.com/acme/security-engineer",
        "ashby:acme:https://jobs.ashbyhq.com/acme/security-analyst",
    ]


def test_job_ids_are_globally_unique_and_namespaced():
    jobs = fetch_all_mock()
    ids = [j.job_id for j in jobs]
    assert len(ids) == len(set(ids))
    assert all(re.match(r"^(greenhouse|lever|ashby):[^:]+:.+$", i) for i in ids)


def test_parsers_take_decoded_json_not_a_response():
    """Parsers are pure: body in, list[Job] out. That is what makes --mock
    exercise the real code path instead of a second implementation."""
    assert parse_greenhouse("x", "X", {}) == []
    assert parse_lever("x", "X", []) == []
    assert parse_ashby("x", "X", {}) == []


# -------------------------------------------------------------- prefilter ---

@pytest.mark.parametrize("title", [
    "Cybersecurity Engineer Intern",
    "AI/ML Research Intern",
    "Detection Engineer Intern",
    "Security Researcher",
    "Software Engineer Intern",
])
def test_include_titles_match_real_titles(title):
    inc = FILTERS["include_titles"]
    assert any(re.search(p, title, re.I) for p in inc), title


def test_bare_sde_regex_does_not_match_the_spelled_out_title():
    """The bug: `sde` looks like it covers "Software Development Engineer".
    It does not — they share no substring. \\bsde\\b plus the spelled-out
    variant is why both titles survive the filter."""
    assert not re.search(r"\bsde\b", "Software Development Engineer", re.I)
    assert re.search(r"\bsde\b", "SDE II", re.I)
    inc = FILTERS["include_titles"]
    assert any(re.search(p, "Software Development Engineer, Core Infra", re.I) for p in inc)


@pytest.mark.parametrize("title", [
    "Staff Software Engineer, Storage",       # too senior
    "Engineering Manager, Platform",          # management track
    "Senior Security Engineer",
    "Lead Machine Learning Engineer",
    "SOC Analyst II",
    "Software Engineer II, Distributed Systems",
    "SDE-2",
    "Enterprise Account Executive",           # wrong function
    "Frontend Engineer, Design Systems",      # wrong discipline
    "Data Scientist, Growth",                 # wrong discipline
])
def test_junk_titles_are_rejected(title):
    inc, exc = FILTERS["include_titles"], FILTERS["exclude_titles"]
    included = any(re.search(p, title, re.I) for p in inc)
    excluded = any(re.search(p, title, re.I) for p in exc)
    assert excluded or not included, f"{title!r} would have survived"


def test_full_mock_funnel_uses_current_role_preferences():
    kept = prefilter(fetch_all_mock(), FILTERS)
    titles = sorted(j.title for j in kept)
    assert titles == [
        "Backend Engineer (Go)",
        "Software Development Engineer, Core Infra",
        "Software Engineer, Networking",
    ]


def test_stale_posting_is_dropped_by_freshness_gate():
    kept = prefilter(fetch_all_mock(), FILTERS)
    assert not any("Senior Software Engineer, Platform" == j.title for j in kept)


def test_wrong_city_dropped_but_remote_kept():
    from jobhunt.fetch import Job
    jobs = [Job(job_id=f"test:location:{i}", ats="test", company="Example",
                title="Security Engineer Intern", location=location,
                url="https://example.invalid", description="Security internship")
            for i, location in enumerate(("San Francisco", "Remote - Global"))]
    assert prefilter(jobs, FILTERS) == [jobs[1]]


def test_allow_remote_is_what_lets_an_out_of_region_remote_role_through():
    """Remote (India)" already matches the `india` location, so it is the
    wrong fixture for this. Use a remote role that names no allowed city."""
    from jobhunt.fetch import Job
    remote = Job(job_id="lever:x:1", ats="lever", company="X",
                 title="Backend Engineer", location="Remote - Global",
                 url="https://example.com", description="Go")

    kept_on = prefilter([remote], dict(FILTERS, allow_remote=True))
    kept_off = prefilter([remote], dict(FILTERS, allow_remote=False))

    assert len(kept_on) == 1
    assert kept_off == []


def test_empty_filters_keep_everything():
    jobs = fetch_all_mock()
    assert len(prefilter(jobs, {})) == len(jobs)


@pytest.mark.parametrize("title", [
    "Cybersecurity Engineer Intern",
    "AI/ML Research Intern",
    "Detection Engineer Intern",
    "Security Researcher",
    "Software Engineer Intern",
    "SOC Analyst L1",
    "Junior Security Analyst",
    "Information Security Trainee",
    "Malware Research Intern",
    "Penetration Tester Intern",
    "Graduate Machine Learning Engineer",
    "Junior AI Engineer",
    "Research Scientist Intern, Machine Learning",
    "Data Science Intern",
    "Junior Data Scientist",
    "Python Developer Intern",
    "Backend Developer - Python",
    "Software Engineering Intern",
    "SDE Intern",
    "Security Research Fellow",
])
def test_early_career_security_ai_and_software_roles_survive(title):
    from jobhunt.fetch import Job
    candidate = Job(job_id="test:role:1", ats="test", company="Example",
                    title=title, location="Bangalore, India",
                    url="https://example.invalid", description="Entry-level role")
    assert prefilter([candidate], FILTERS) == [candidate]
