"""Tests for internship search in Bangalore with stipend and domain filtering."""
from __future__ import annotations

import pytest
from jobhunt.fetch import Job
from jobhunt.prefilter import extract_annual, extract_stipend, prefilter


def _mk_job(
    title: str, location: str, description: str, salary: str | None = None,
    company: str = "Acme Corp",
) -> Job:
    return Job(
        job_id="test:acme:1",
        ats="greenhouse",
        company=company,
        title=title,
        location=location,
        url="https://example.com/job/1",
        description=description,
        salary=salary,
    )


# ----------------------------------------------------------- extract_stipend ---

@pytest.mark.parametrize("text,expected", [
    ("Stipend: ₹30,000 / month", 30000.0),
    ("Stipend: 35k/month", 35000.0),
    ("Stipend: Rs. 40,000 pm", 40000.0),
    ("Stipend: 25,000 - 35,000 / month", 35000.0),
    ("Stipend: 25k - 35k / month", 35000.0),
    ("INR 50,000 per month", 50000.0),
    ("Stipend of 30,000 INR per month", 30000.0),
    ("4.8 LPA", 40000.0),
    ("3.6 LPA", 30000.0),
    ("Competitive stipend and perks", None),
    ("Unpaid internship", 0.0),
    ("Stipend: ₹15,000 / month", 15000.0),
    ("Stipend: 20k", 20000.0),
    ("Stipend: ₹35,000", 35000.0),
    ("Stipend: 30000", 30000.0),
    ("Stipend: ₹15,000 per fortnight", 32500.0),
    ("Stipend: 800 per fortnight", 800 * 26 / 12),
    ("Stipend: 30,000 INR per fortnight", 30000 * 26 / 12),
    ("Salary: 500 - 800 per fortnight", 800 * 26 / 12),
    ("Stipend: ₹10,000 - ₹12,000 per week", 12000 * 52 / 12),
    ("₹1,000 - ₹2,000/week", 2000 * 52 / 12),
    ("Training duration: 1 fortnight. Stipend: 800 per fortnight", 800 * 26 / 12),
    ("Training duration: 1 - 2 fortnights. Stipend: 500 - 800 per fortnight", 800 * 26 / 12),
    ("PPO 8 LPA but current stipend is ₹30,000/month", 30000.0),
    ("Training duration: 1 fortnight. Stipend: ₹30,000/month", 30000.0),
    ("Duration: 3 - 6 months. We offer a competitive stipend.", None),
    ("Stipend is competitive. Duration: 26 - 30 days.", None),
    ("Stipend: Best in class. Top 30 students will be selected.", None),
    ("Stipend: Negotiable. 40 hours per week.", None),
    ("Write 30 per month.", None),
    ("Experience: 1 - 3 years. Competitive stipend.", None),
    ("Is it a Paid/Unpaid internship? It is a paid Internship and comes with a lot more", None),
    ("Duration: 3 - 6 months. Stipend: 25,000 - 35,000 / month", 35000.0),
    ("Experience: 1 - 2 years. Requirements: 3 - 5 projects. Stipend: 25k - 35k", 35000.0),
    ("This is not an unpaid internship.", None),
    ("This internship is unpaid.", 0.0),
    ("", None),
    (None, None),
])
def test_extract_stipend_values(text, expected):
    assert extract_stipend(None, text) == expected


def test_salary_field_takes_precedence_over_duration_in_description():
    salary = "Stipend: ₹35,000 / month"
    desc = "Duration: 3 - 6 months. Requirements: 1 - 2 years experience."
    assert extract_stipend(salary, desc) == 35000.0


def test_future_salary_components_stay_masked_before_current_stipend():
    description = (
        "PPO: 8 LPA; salary after conversion: 12 LPA; "
        "current stipend: ₹30,000/month"
    )

    assert extract_stipend(None, description) == 30000.0
    assert extract_annual(None, description) is None


def test_future_pay_mask_stops_at_hyphenated_stipend_label():
    description = (
        "PPO: 8 LPA; salary after conversion: 12 LPA; "
        "Stipend - ₹30,000/month"
    )

    assert extract_stipend(None, description) == 30000.0
    assert extract_annual(None, description) is None


def test_future_pay_mask_stops_before_currency_prefixed_stipend():
    description = "PPO 8 LPA; Stipend ₹30,000/month"

    assert extract_stipend(None, description) == 30000.0
    assert extract_annual(None, description) is None


@pytest.mark.parametrize("conditional_pay", [
    "Salary: INR 30,000/month after conversion",
    "Pay: 12 LPA after conversion",
])
def test_salary_label_with_conversion_continuation_stays_masked(conditional_pay):
    description = f"PPO 8 LPA; {conditional_pay}"

    assert extract_stipend(None, description) is None
    assert extract_annual(None, description) is None


def test_current_salary_label_still_ends_future_pay_mask():
    description = "PPO 8 LPA; current salary: INR 30,000/month"

    assert extract_stipend(None, description) == 30000.0
    assert extract_annual(None, description) is None


def test_future_pay_mask_stops_at_sentence_boundary_before_current_salary():
    description = "PPO 8 LPA. Salary: ₹30,000/month."

    assert extract_stipend(None, description) == 30000.0
    assert extract_annual(None, description) is None


def test_future_salary_after_conversion_is_masked_after_current_stipend():
    description = "Current stipend: ₹30,000/month. Salary after conversion: 12 LPA."

    assert extract_stipend(None, description) == 30000.0
    assert extract_annual(None, description) is None


# --------------------------------------------------------- prefilter stipend ---

def test_sub_25k_stipend_is_dropped():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
    }
    j1 = _mk_job("Software Engineer Intern", "Bangalore", "Stipend: ₹15,000 / month")
    j2 = _mk_job("Cybersecurity Intern", "Bangalore", "Stipend: 20k per month")
    j3 = _mk_job("Network Intern", "Bangalore", "Unpaid internship")
    assert prefilter([j1, j2, j3], cfg) == []


def test_above_25k_stipend_is_kept():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
    }
    j1 = _mk_job("Software Engineer Intern", "Bangalore", "Stipend: ₹30,000 / month")
    j2 = _mk_job("Cybersecurity Intern", "Bangalore", "Stipend: 40k per month")
    kept = prefilter([j1, j2], cfg)
    assert len(kept) == 2


def test_weekly_pay_is_compared_at_monthly_equivalent_but_monthly_pay_is_unchanged():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
    }
    weekly = _mk_job(
        "Software Engineer Intern", "Bangalore", "Training stipend",
        salary="₹7,000 - ₹8,000 per week",
    )
    monthly_below_floor = _mk_job(
        "Cybersecurity Intern", "Bangalore", "Internship stipend",
        salary="₹20,000/month",
    )

    assert prefilter([weekly, monthly_below_floor], cfg) == [weekly]


def test_stipend_range_above_25k_is_kept():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
        "require_min_stipend": True,
    }
    j1 = _mk_job("Software Engineer Intern", "Bangalore", "Stipend: 25,000 - 35,000 / month")
    j2 = _mk_job("Network Security Intern", "Bangalore", "Duration: 3 - 6 months.", salary="Stipend: ₹35,000 / month")
    kept = prefilter([j1, j2], cfg)
    assert len(kept) == 2


def test_non_salary_counts_do_not_bypass_require_min_stipend():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
        "require_min_stipend": True,
    }
    j1 = _mk_job("Software Engineer Intern", "Bangalore", "Stipend: Best in class. Top 30 students will be selected.")
    j2 = _mk_job("Cybersecurity Intern", "Bangalore", "Stipend is competitive. Duration: 26 - 30 days.")
    j3 = _mk_job("Network Intern", "Bangalore", "Stipend: Negotiable. 40 hours per week.")
    assert prefilter([j1, j2, j3], cfg) == []


def test_require_min_stipend_drops_unstated_compensation():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
        "require_min_stipend": True,
    }
    j_unstated = _mk_job("Software Engineer Intern", "Bangalore", "Competitive stipend")
    j_stated = _mk_job("Network Security Intern", "Bangalore", "Stipend: ₹35,000 / month")
    kept = prefilter([j_unstated, j_stated], cfg)
    assert kept == [j_stated]


def test_required_stipend_rejects_zero_annual_but_keeps_positive_annual():
    cfg = {
        "include_titles": [r"."],
        "require_min_stipend": True,
    }
    zero_annual = _mk_job("Software Engineer Intern", "Bangalore", "desc", salary="0 LPA")
    positive_annual = _mk_job("Software Engineer Intern", "Bangalore", "desc", salary="4 LPA")

    assert prefilter([zero_annual, positive_annual], cfg) == [positive_annual]


def test_optional_min_stipend_keeps_unstated_compensation():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
        "require_min_stipend": False,
    }
    j_unstated = _mk_job("Software Engineer Intern", "Bangalore", "Competitive stipend")
    kept = prefilter([j_unstated], cfg)
    assert kept == [j_unstated]


# ------------------------------------------------------ internship_only gate ---

def test_internship_only_filters_out_fulltime_roles():
    cfg = {
        "include_titles": [r"."],
        "internship_only": True,
    }
    fulltime = _mk_job("Software Engineer", "Bangalore", "Full-time role")
    intern = _mk_job("Software Engineer Intern", "Bangalore", "Internship role")
    intern_fulltime = _mk_job("Software Engineer Intern", "Bangalore", "Internship role")
    intern_fulltime.employment_type = "Full-time"
    trainee = _mk_job("Network Security Trainee", "Bangalore", "Trainee role")
    apprentice = _mk_job("Cybersecurity Apprentice", "Bangalore", "Apprentice role")

    kept = prefilter([fulltime, intern, intern_fulltime, trainee, apprentice], cfg)
    assert fulltime not in kept
    assert len(kept) == 4


# ---------------------------------------- domain and location configurations ---

@pytest.mark.parametrize("title", [
    "Network Engineer Intern",
    "Network Security Intern",
    "Networking Intern",
    "Networking Internship",
    "Internship Networking",
    "Cybersecurity Intern",
    "Security Engineer Intern",
    "Software Engineer Intern",
    "Software Development Engineer Intern",
    "Backend Engineering Intern",
])
def test_networking_cybersecurity_and_swe_internships_match_config(title):
    import yaml
    from pathlib import Path
    cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8"))
    inc = cfg["filters"]["include_titles"]
    import re
    assert any(re.search(p, title, re.IGNORECASE) for p in inc), f"Title did not match: {title}"


def test_configured_title_rules_accept_web_internship():
    import yaml
    from pathlib import Path

    config = yaml.safe_load(
        (Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8")
    )
    job = _mk_job("Web Internship", "Bangalore", "Build web applications.")

    assert prefilter([job], config["filters"]) == [job]


def test_part_time_titles_still_require_a_configured_technical_domain():
    import yaml
    from pathlib import Path

    config = yaml.safe_load(
        (Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8")
    )
    filters = {
        **config["filters"],
        "recognized_companies": config["recognized_companies"],
    }
    jobs = [
        _mk_job("Part-time Financial Analyst", "Bangalore", "desc", company="Google"),
        _mk_job("Part-time Security Analyst", "Bangalore", "desc", company="Google"),
        _mk_job("Part-time Software Engineer", "Bangalore", "desc", company="Google"),
    ]

    assert [job.title for job in prefilter(jobs, filters)] == [
        "Part-time Security Analyst",
        "Part-time Software Engineer",
    ]


def test_bangalore_karnataka_location_requirement():
    cfg = {
        "locations": ["bangalore", "bengaluru", "karnataka"],
        "allow_remote": False,
    }
    j_blr = _mk_job("Software Engineer Intern", "Bangalore, Karnataka, India", "desc")
    j_bengaluru = _mk_job("Security Intern", "Bengaluru, India", "desc")
    j_delhi = _mk_job("Network Intern", "New Delhi, India", "desc")
    j_foreign_remote = _mk_job("Backend Intern", "Remote - US", "desc")

    kept = prefilter([j_blr, j_bengaluru, j_delhi, j_foreign_remote], cfg)
    assert kept == [j_blr, j_bengaluru]


def test_commitment_salary_replaced_by_extracted_stipend():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
    }
    # Lever sets salary="Full Time" or "Intern"
    j = _mk_job("Software Engineer Intern", "Bangalore", "Stipend: ₹35,000 / month", salary="Full Time")
    kept = prefilter([j], cfg)
    assert len(kept) == 1
    assert kept[0].salary == "₹35,000/mo"


def test_paid_unpaid_faq_not_treated_as_zero_stipend():
    cfg = {
        "include_titles": [r".*intern.*"],
        "locations": ["bangalore"],
        "min_stipend": 25000,
        "require_min_stipend": False,
    }
    # FAQ mentioning "Paid/Unpaid" should be unstated compensation (None), not 0.0
    j = _mk_job("SDE Intern", "Bangalore", "Is it a Paid/Unpaid internship? It is a paid Internship and comes with a lot more")
    kept = prefilter([j], cfg)
    assert len(kept) == 1


# ------------------------------ full-time, part-time & apprenticeship tests ---

@pytest.mark.parametrize("title", [
    "Software Engineer",
    "Backend Engineer",
    "Full Stack Engineer",
    "SDE",
    "Cybersecurity Engineer",
    "Security Analyst",
    "SOC Analyst",
    "Network Engineer",
    "Network Security Engineer",
    "Software Engineering Apprentice",
    "Network Security Trainee",
    "Part-time Software Engineer",
    "Part-time Security Analyst",
])
def test_expanded_roles_match_config(title):
    import yaml
    from pathlib import Path
    cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8"))
    inc = cfg["filters"]["include_titles"]
    import re
    assert any(re.search(p, title, re.IGNORECASE) for p in inc), f"Title did not match: {title}"


def test_remote_and_bangalore_locations_with_allow_remote():
    cfg = {
        "locations": ["bangalore", "bengaluru", "karnataka", "india"],
        "allow_remote": True,
    }
    j1 = _mk_job("Software Engineer", "Bengaluru, Karnataka, India", "desc")
    j2 = _mk_job("Security Engineer", "Remote, India", "desc")
    j3 = _mk_job("Network Engineer", "Bangalore", "desc")
    j4 = _mk_job("Backend Engineer", "Remote - US only", "desc")
    j5 = _mk_job("SDE", "London, UK", "desc")

    kept = prefilter([j1, j2, j3, j4, j5], cfg)
    assert j1 in kept
    assert j2 in kept
    assert j3 in kept
    assert j4 not in kept
    assert j5 not in kept


def test_concurrent_fetch_all_with_mock(monkeypatch):
    from jobhunt.fetch import fetch_all

    def mock_fetch(ats, slug, company=None, session=None, warnings=None):
        return [_mk_job(f"Role at {company}", "Bangalore", "desc")]

    from jobhunt import fetch
    monkeypatch.setattr(fetch, "fetch_board", mock_fetch)

    companies = [
        {"ats": "greenhouse", "slug": f"comp{i}", "name": f"Company {i}"}
        for i in range(10)
    ]
    results = fetch_all(companies, max_workers=4)
    assert len(results) == 10


