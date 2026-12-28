"""Zero-network tests for annual floor, recognized-company gate, digest UI, and CLI integration."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import cli, digest
from jobhunt.fetch import Job
from jobhunt.prefilter import (
    _build_recognized_set,
    _is_recognized,
    extract_annual,
    extract_stipend,
    prefilter,
)


def _mk_job(
    job_id: str = "test:co:1",
    ats: str = "test",
    company: str = "Acme",
    title: str = "Software Engineer Intern",
    location: str = "Bengaluru, India",
    url: str = "https://example.invalid/job/1",
    description: str = "Python engineering role.",
    salary: str | None = None,
    score: float | None = None,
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
        score=score,
    )


# -------------------------------------------- recognized-company gating ---

def test_unstated_pay_recognized_kept():
    j = _mk_job(company="Google", salary=None, description="Great engineering internship.")
    kept = prefilter([j], {"recognized_companies": ["Google"]})
    assert kept == [j]
    assert j.salary == "Unstated (Recognized Co.)"


def test_unstated_pay_unknown_dropped():
    j = _mk_job(company="RandomStartup123", salary=None, description="Great engineering internship.")
    kept = prefilter([j], {"recognized_companies": ["Google"]})
    assert kept == []


def test_stated_pay_above_threshold_kept():
    j_monthly = _mk_job(
        job_id="test:1",
        company="RandomStartup123",
        salary="₹30,000/mo",
        description="Internship",
    )
    j_annual = _mk_job(
        job_id="test:2",
        company="RandomStartup123",
        salary="4 LPA",
        description="Full-time entry level",
    )
    cfg = {
        "min_stipend": 25000,
        "min_annual": 350000,
        "recognized_companies": ["Google"],
    }
    kept = prefilter([j_monthly, j_annual], cfg)
    assert kept == [j_monthly, j_annual]


def test_stated_pay_below_threshold_dropped():
    j_monthly = _mk_job(
        job_id="test:1",
        company="Google",
        salary="₹15,000/mo",
        description="Internship",
    )
    j_annual = _mk_job(
        job_id="test:2",
        company="Google",
        salary="2 LPA",
        description="Full-time entry level",
    )
    cfg = {
        "min_stipend": 25000,
        "min_annual": 350000,
        "recognized_companies": ["Google"],
    }
    assert prefilter([j_monthly, j_annual], cfg) == []


def test_annual_below_3_5_lpa_dropped():
    j_lpa = _mk_job(job_id="test:1", company="Google", salary="3 LPA")
    j_yr = _mk_job(job_id="test:2", company="Google", salary="₹300,000/year")
    j_short = _mk_job(job_id="test:3", company="Google", salary="₹2.4L per annum")
    j_edge = _mk_job(job_id="test:4", company="Google", salary="3.49 LPA")

    cfg = {"min_annual": 350000, "recognized_companies": ["Google"]}
    assert prefilter([j_lpa, j_yr, j_short, j_edge], cfg) == []


def test_annual_above_3_5_lpa_kept():
    j_lpa = _mk_job(job_id="test:1", company="RandomStartup123", salary="4 LPA")
    j_yr = _mk_job(job_id="test:2", company="RandomStartup123", salary="₹400,000/year")
    j_floor = _mk_job(job_id="test:3", company="RandomStartup123", salary="3.5 LPA")

    cfg = {"min_annual": 350000, "recognized_companies": ["Google"]}
    assert prefilter([j_lpa, j_yr, j_floor], cfg) == [j_lpa, j_yr, j_floor]


# -------------------------------------- opt-in, matching, currency, parse ---

def test_opt_in_gating_and_require_min_stipend_override():
    # Absent recognized_companies key -> gate inactive, unstated pay kept without mutation.
    j_absent = _mk_job(company="RandomStartup123", salary=None)
    assert prefilter([j_absent], {"min_stipend": 25000, "min_annual": 350000}) == [j_absent]
    assert j_absent.salary is None

    # Explicit empty list -> gate IS active and drops unstated pay from unknown companies.
    j_empty_list = _mk_job(company="RandomStartup123", salary=None)
    assert prefilter([j_empty_list], {"recognized_companies": []}) == []

    # require_min_stipend=True overrides recognized_companies and drops unstated pay.
    j_rec = _mk_job(company="Google", salary=None)
    assert prefilter([j_rec], {"require_min_stipend": True, "recognized_companies": ["Google"]}) == []


def test_allow_unstated_locations_keeps_matching_city_but_enforces_pay_floors():
    blr_unknown = _mk_job(job_id="test:blr", company="LocalStartup", location="Bengaluru, India", salary=None)
    remote_unknown = _mk_job(job_id="test:rem", company="LocalStartup", location="Remote", salary=None)
    blr_low_pay = _mk_job(job_id="test:low", company="LocalStartup", location="Bangalore", salary="₹15,000/mo")
    cfg = {
        "min_stipend": 25000,
        "min_annual": 350000,
        "recognized_companies": ["Google"],
        "allow_unstated_locations": ["bangalore", "bengaluru"],
    }
    kept = prefilter([blr_unknown, remote_unknown, blr_low_pay], cfg)
    assert kept == [blr_unknown]
    assert blr_unknown.salary == "Unstated"

    blr_strict = _mk_job(job_id="test:strict", company="LocalStartup", location="Bengaluru, India", salary=None)
    assert prefilter([blr_strict], {**cfg, "require_min_stipend": True}) == []


def test_recognized_company_matching_positives_and_false_positive_guards():
    recognized_list = [
        "Google",
        "Amazon",
        "Amazon Web Services",
        "Microsoft",
        "Microsoft Development Center",
        "Razorpay",
        "Razorpay Software",
        "Zoho Corporation Pvt. Ltd.",
        "TCS",
        "SAP",
        "HP",
        "Uber",
        "Visa",
        "AT&T",
    ]
    rec_set = _build_recognized_set(recognized_list)

    for positive in (
        "Google LLC",
        "Google India Pvt. Ltd.",
        "Visa Inc.",
        "Visa India Pvt Ltd",
        "Amazon Web Services (AWS) India Pvt. Ltd.",
        "Microsoft (India) Development Center",
        "Razorpay Software Pvt. Ltd.",
        "Zoho",
        "ATT",
        "AT&T",
    ):
        assert _is_recognized(positive, rec_set) is True, positive

    for false_positive in (
        "Logistics",
        "TCSE",
        "Sapiens",
        "PHP",
        "Kubernetes",
        "Advisory",
        "Visa Sponsorship Services",
        "Visa Software",
    ):
        assert _is_recognized(false_positive, rec_set) is False, false_positive


def test_foreign_currency_handling_and_gate_preservation():
    for text in (
        "$120,000 - $150,000/year",
        "USD 5000/month",
        "€60k",
        "5000 EUR per month",
        "CA$90,000",
        "CNY 30,000/month",
        "TWD 35,000/mo",
        "THB 35,000/mo",
        "35,000 THB/mo",
    ):
        assert extract_annual(text, None) is None
        assert extract_stipend(text, None) is None

    j_rec = _mk_job(job_id="t:1", company="Google", salary="$120,000/year")
    j_unk = _mk_job(job_id="t:2", company="RandomStartup123", salary="$120,000/year")
    cfg = {"min_annual": 350000, "recognized_companies": ["Google"]}

    kept = prefilter([j_rec, j_unk], cfg)
    assert kept == [j_rec]
    assert j_rec.salary == "$120,000/year"

    j_cny = _mk_job(job_id="t:3", company="RandomStartup123", salary="CNY 30,000/month")
    j_twd = _mk_job(job_id="t:4", company="RandomStartup123", salary="TWD 35,000/mo")
    assert prefilter([j_cny, j_twd], cfg) == []


@pytest.mark.parametrize("salary,description,expected", [
    ("3.5 LPA", None, 350000.0),
    ("4 - 6 LPA", None, 600000.0),
    ("CTC 4 LPA", None, 400000.0),
    (None, "4.5 lakhs; CTC: 6 LPA", 600000.0),
    (None, "₹4L; CTC ₹6L", 600000.0),
    (None, "Annual salary; current stipend is INR 4.5 Lakhs", None),
    (None, "Annual salary; stipend INR 4L", None),
    (None, "Annual salary: 4.5 Lakhs", 450000.0),
    ("₹32L – ₹48L per annum", None, 4800000.0),
    ("Rs. 4.5L", None, None),
    ("INR 6L", None, None),
    (None, "CTC: 5 Lakhs per annum", 500000.0),
    (None, "Compensation: 4.5 Lacs", None),
    (None, "CTC: 5 Lakhs", 500000.0),
    ("₹5 lakhs per annum", None, 500000.0),
    ("8 lakhs", None, None),
    (None, "8 lacs", None),
    (None, "Salary: 8 lakhs", None),
    ("₹8 lakh", None, None),
    (None, "8 lakh per annum", 800000.0),
    ("INR 480000 per annum", None, 480000.0),
    ("₹ 3,60,000 p.a.", None, 360000.0),
    ("₹400,000 - ₹600,000/yr", None, 600000.0),
    ("₹350k per year", None, 350000.0),
    ("4,00,000 - 6,00,000 INR/yr", None, 600000.0),
    # Monthly expressions must NEVER be multiplied by 12 in extract_annual.
    (None, "Stipend: ₹30,000 / month", None),
    ("1.2 lakhs/month", None, None),
    ("₹1L per month", None, None),
])
def test_extract_annual_vs_extract_stipend_separation(salary, description, expected):
    assert extract_annual(salary, description) == expected


def test_ctc_label_remains_available_to_monthly_salary_extraction():
    assert extract_stipend("CTC 4 LPA", None) == pytest.approx(400000 / 12)


def test_min_stipend_boundary_and_description_salary_population():
    j_at_floor = _mk_job(job_id="s:1", company="UnknownCo", salary="₹25,000/mo")
    j_above = _mk_job(job_id="s:2", company="UnknownCo", salary="₹25,001/mo")
    j_desc = _mk_job(
        job_id="s:3",
        company="UnknownCo",
        salary=None,
        description="Stipend: ₹35,000/mo for 6 months",
    )
    cfg = {"min_stipend": 25000, "min_annual": 350000, "recognized_companies": ["Google"]}

    kept = prefilter([j_at_floor, j_above, j_desc], cfg)
    assert kept == [j_at_floor, j_above, j_desc]
    assert j_desc.salary == "₹35,000/mo"


# ---------------------------------------------- digest.build enhancements ---

def test_digest_card_salary_pills_quick_scan_and_source_stats():
    jobs = [
        _mk_job(
            job_id="gh:cloudsek:1",
            ats="greenhouse",
            company="CloudSEK",
            title="Security Intern & Part-Time Researcher",
            location="Bengaluru, India (Hybrid)",
            salary="₹35,000/mo",
            score=8.5,
        ),
        _mk_job(
            job_id="lever:google:2",
            ats="lever",
            company="Google <India>",
            title="Entry-Level Apprentice Trainee",
            location="Remote",
            salary="Unstated (Recognized Co.)",
            score=9.0,
        ),
        _mk_job(
            job_id="ashby:acme:3",
            ats="ashby",
            company="Acme",
            title="Backend Engineer",
            location="Chennai",
            salary=None,
            score=None,
        ),
    ]
    source_counts = {
        "ats_boards": 120,
        "remotive": 15,
        "adzuna": 0,
        "warnings": ["Adzuna quota exceeded (429)"],
    }

    subject, html_doc = digest.build(
        jobs,
        scanned=135,
        candidates=10,
        stats={"tracked": 5, "applied": 1},
        screened=3,
        passed_filters=12,
        source_counts=source_counts,
    )

    assert subject.startswith("Search incomplete")
    assert "Search incomplete:" in html_doc
    # Salary lines (TEXT for stated, MUTED for Unstated).
    assert f'color:{digest.TEXT};font-size:13px;font-weight:600;margin-top:6px;">💰 ₹35,000/mo</div>' in html_doc
    assert f'color:{digest.MUTED};font-size:13px;font-weight:600;margin-top:6px;">💰 Unstated (Recognized Co.)</div>' in html_doc
    assert html_doc.count("💰 ") == 2  # None salary card omits 💰 line

    # Role-type & work-mode pills.
    for pill in ("Intern", "Part-Time", "Entry-Level", "Apprentice", "Trainee", "Bangalore", "Hybrid", "Remote"):
        assert f">{pill}</span>" in html_doc

    # Quick-scan ordered list with HTML escaping and fallbacks.
    assert "Quick scan" in html_doc
    assert "<ol " in html_doc
    assert "<li " in html_doc
    link_style = f'style="color:{digest.ACCENT};text-decoration:none;font-weight:600;"'
    assert f'<a href="https://example.invalid/job/1" {link_style}>Security Intern &amp; Part-Time Researcher</a> @ CloudSEK — 8.5 — ₹35,000/mo' in html_doc
    assert f'<a href="https://example.invalid/job/1" {link_style}>Entry-Level Apprentice Trainee</a> @ Google &lt;India&gt; — 9.0 — Unstated (Recognized Co.)' in html_doc
    assert f'<a href="https://example.invalid/job/1" {link_style}>Backend Engineer</a> @ Acme — — — Unstated' in html_doc

    # Header source stats & warning.
    assert "Sources: ATS boards (120) · Remotive (15) · Adzuna (0)" in html_doc
    assert "⚠️ Adzuna quota exceeded (429)" in html_doc


def test_digest_zero_match_source_counts_and_backward_compatibility():
    source_counts = {
        "ats_boards": 42,
        "remotive": 8,
        "warnings": ["SERPAPI_API_KEY missing, skipped", "SERPAPI_API_KEY missing, skipped"],
    }
    subject, doc = digest.build(
        [],
        scanned=50,
        candidates=0,
        stats={},
        source_counts=source_counts,
        drop_counts={"title": 35, "location": 15},
    )
    assert subject.startswith("No new matches today")
    assert doc.count("Sources: ATS boards (42) · Remotive (8)") == 1
    assert doc.count("⚠️ SERPAPI_API_KEY missing, skipped") == 1
    assert doc.count("Drops: title: 35 · location: 15") == 1

    # source_counts=None preserves backward-compatible output without Sources/warnings lines.
    _, doc_legacy = digest.build([_mk_job(salary="₹30,000/mo", score=8.0)], 10, 2, {}, source_counts=None)
    assert "Sources:" not in doc_legacy
    assert "⚠️" not in doc_legacy


def test_digest_emits_only_http_or_https_application_links():
    valid_url = "https://apply.example/jobs/1"
    jobs = [
        _mk_job(job_id="valid:1", url=valid_url, score=8.0),
        _mk_job(job_id="invalid:1", url="javascript:alert(1)", score=8.0),
    ]

    _, doc = digest.build(jobs, scanned=2, candidates=2, stats={})

    assert doc.count(f'href="{valid_url}"') == 2  # quick scan and job card
    assert "href=\"javascript:" not in doc
    assert doc.count("No valid application link") == 1


# -------------------------------------------- CLI fetch_configured wiring ---

def test_cli_fetch_configured_merges_recognized_companies_and_passes_source_counts(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "companies.yaml").write_text(
        yaml.safe_dump({"companies": [{"name": "CloudSEK", "ats": "greenhouse", "slug": "cloudsek"}]}),
        encoding="utf-8",
    )
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "companies_file": "companies.yaml",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "max_per_digest": 10,
        "score_threshold": 5,
        "filters": {
            "include_titles": [r"intern"],
            "locations": ["bangalore", "bengaluru"],
            "min_stipend": 25000,
            "min_annual": 350000,
            "max_age_days": 7,
        },
        "internship_filters": {"max_age_days": 30, "recognized_companies": ["Google"]},
        "sources": {"use_companies_file": True, "feeds": {"remotive": True}},
    }), encoding="utf-8")

    # Unstated-pay job from CloudSEK (in companies.yaml) and Google (in recognized_companies) survive;
    # unstated-pay job from RandomStartup123 is dropped by the merged recognized_companies gate.
    fetched = [
        _mk_job(job_id="gh:cloudsek:1", company="CloudSEK", title="Security Intern", location="Bengaluru", url="https://example.invalid/job/1", salary=None),
        _mk_job(job_id="remotive:2", company="Google", title="Software Engineer Intern", location="Bengaluru", url="https://example.invalid/job/2", salary=None),
        _mk_job(job_id="remotive:3", company="RandomStartup123", title="Software Engineer Intern", location="Bengaluru", url="https://example.invalid/job/3", salary=None),
    ]
    counts = {"ats_boards": 1, "remotive": 2, "warnings": ["Adzuna key missing, skipped"]}
    mock_fetch_cfg = Mock(return_value=(fetched, counts))
    mock_send = Mock()
    monkeypatch.setattr(cli, "fetch_configured", mock_fetch_cfg)
    monkeypatch.setattr(cli.mailer, "send", mock_send)

    rc = cli.main(["run", "--internship", "--scorer", "keyword", "--no-draft", "--send"])
    assert rc == 0
    mock_fetch_cfg.assert_called_once()
    assert mock_fetch_cfg.call_args.args[1] == [{"name": "CloudSEK", "ats": "greenhouse", "slug": "cloudsek"}]
    effective_filters = mock_fetch_cfg.call_args.args[0]["filters"]
    assert effective_filters["max_age_days"] == 30
    assert effective_filters["internship_only"] is True
    assert "Google" in effective_filters["recognized_companies"]

    stdout = capsys.readouterr().out
    assert "! Adzuna key missing, skipped" in stdout

    digest_html = (tmp_path / "out" / "digest.html").read_text(encoding="utf-8")
    assert "CloudSEK" in digest_html
    assert "Google" in digest_html
    assert "RandomStartup123" not in digest_html
    assert "Unstated (Recognized Co.)" in digest_html
    assert "Sources: ATS boards (1) · Remotive (2)" in digest_html
    assert "⚠️ Adzuna key missing, skipped" in digest_html
    mock_send.assert_called_once()
    assert "Sources: ATS boards (1) · Remotive (2)" in mock_send.call_args.args[1]


def test_cli_zero_scanned_all_sources_down_exits_incomplete(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "profile.json").write_text('{"core_skills": ["Python"]}', encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({
        "profile_file": "profile.json",
        "seen_file": "seen.json",
        "digest_file": "out/digest.html",
        "tracker_csv": "out/tracker.csv",
        "sources": {"use_companies_file": False, "feeds": {"remotive": True}},
    }), encoding="utf-8")

    monkeypatch.setattr(
        cli,
        "fetch_configured",
        Mock(return_value=([], {"ats_boards": 0, "remotive": 0, "warnings": ["All sources down"]})),
    )
    mock_send = Mock()
    monkeypatch.setattr(cli.mailer, "send", mock_send)

    rc = cli.main(["run", "--send"])
    assert rc == 1
    mock_send.assert_called_once()
    subj, body = mock_send.call_args.args
    assert subj.startswith("Search incomplete")
    assert "Search incomplete:" in body
    assert "Scanned 0 postings" not in body
    assert "Sources: ATS boards (0) · Remotive (0)" in body
    assert "⚠️ All sources down" in body


def test_prefilter_stats_out_reports_per_stage_drops():
    jobs = [
        _mk_job(job_id="1", company="Google", title="Backend Intern", location="Bengaluru", salary=None),
        _mk_job(job_id="2", company="Google", title="Account Executive", location="Bengaluru", salary=None),
        _mk_job(job_id="3", company="Google", title="Backend Intern", location="Berlin", salary=None),
        _mk_job(job_id="4", company="RandomCo", title="Backend Intern", location="Bengaluru", salary=None),
    ]
    drops: dict[str, int] = {}
    kept = prefilter(
        jobs,
        {
            "include_titles": ["intern"],
            "locations": ["bengaluru"],
            "allow_remote": False,
            "recognized_companies": ["Google"],
        },
        stats_out=drops,
    )
    assert [j.job_id for j in kept] == ["1"]
    assert drops["title"] == 1
    assert drops["location"] == 1
    assert drops["unrecognized_no_pay"] == 1


def test_digest_drop_counts_and_near_miss_url_sanitization():
    near = [
        Job(
            job_id="nm:1", ats="greenhouse", company="Acme", title="SWE Intern",
            location="Bengaluru", url="javascript:alert(1)", description="desc",
            salary="₹25,000/mo", score=5.5, reason="Strong Python, verify graduation",
        ),
        Job(
            job_id="nm:2", ats="lever", company="Beta", title="Backend Intern",
            location="Remote", url="https://example.invalid/near", description="desc",
            salary=None, score=5.2, reason="Close fit",
        ),
    ]
    subj, html_doc = digest.build(
        [],
        scanned=100,
        candidates=10,
        stats={"tracked": 5, "applied": 0},
        screened=10,
        passed_filters=20,
        drop_counts={"title": 50, "location": 30, "already_seen": 10},
        near_misses=near,
    )
    assert subj.startswith("0 top matches, 2 near misses — ")
    assert "Drops: title: 50 · location: 30 · already seen: 10" in html_doc
    assert "Near misses (5.0–5.9)" in html_doc
    assert "javascript:alert(1)" not in html_doc
    assert 'href="https://example.invalid/near"' in html_doc


def test_digest_isolated_board_404_warns_without_marking_search_incomplete():
    counts = {
        "ats_boards": 19212,
        "remotive": 10,
        "warnings": ["greenhouse/enterpret -> HTTP 404"],
    }
    assert digest.has_http_failure(counts) is False

    subject, html_doc = digest.build(
        [],
        scanned=19222,
        candidates=0,
        stats={"tracked": 5, "applied": 0},
        source_counts=counts,
        drop_counts={"title": 19000, "location": 222},
    )
    assert subject.startswith("No new matches today")
    assert "Search incomplete" not in html_doc
    assert html_doc.count("⚠️ greenhouse/enterpret -&gt; HTTP 404") == 1
    assert html_doc.count("Sources: ATS boards (19,212) · Remotive (10)") == 1
    assert html_doc.count("Drops: title: 19000 · location: 222") == 1

    # Isolated detail 404/410 with live ATS boards also warns cleanly without outage.
    assert digest.has_http_failure({
        "ats_boards": 500,
        "warnings": ["smartrecruiters/coface/12345 details -> HTTP 410"],
    }) is False


@pytest.mark.parametrize("counts", [
    {"ats_boards": 0, "warnings": ["greenhouse/enterpret -> HTTP 404"]},
    {"warnings": ["greenhouse/enterpret -> HTTP 404"]},
    {"ats_boards": 500, "warnings": ["Remotive -> HTTP 404"]},
    {"ats_boards": 500, "warnings": ["greenhouse/enterpret -> HTTP 503"]},
    {"ats_boards": 500, "warnings": [
        "greenhouse/a -> HTTP 404",
        "greenhouse/b -> HTTP 404",
        "greenhouse/c -> HTTP 404",
    ]},
])
def test_digest_total_outages_feed_404_and_widespread_404_still_fail(counts):
    assert digest.has_http_failure(counts) is True
    subject, html_doc = digest.build([], scanned=0, candidates=0, stats={}, source_counts=counts)
    assert subject.startswith("Search incomplete")
    assert "Search incomplete:" in html_doc


def test_configured_companies_and_sources_remain_in_sync():
    from jobhunt import fetch as fetch_mod

    root = Path(__file__).resolve().parent.parent
    cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
    companies = yaml.safe_load((root / "companies.yaml").read_text(encoding="utf-8"))["companies"]

    allowed = fetch_mod.enabled_ats(cfg["sources"])
    seen_keys: set[tuple[str, str]] = set()
    by_name: dict[str, dict] = {}
    for entry in companies:
        ats = entry["ats"]
        slug = entry["slug"]
        assert ats in fetch_mod.ENDPOINTS
        assert ats in allowed, f"{ats} is used in companies.yaml but disabled in config.yaml"
        assert isinstance(slug, str) and slug.strip()
        assert isinstance(entry.get("name"), str) and entry["name"].strip()
        key = (ats, slug.lower())
        assert key not in seen_keys, f"Duplicate board entry: {key}"
        seen_keys.add(key)
        by_name[entry["name"].lower()] = entry

    assert by_name["enterpret"]["ats"] == "rippling"
    assert by_name["enterpret"]["slug"] == "enterpret-careers"


def test_digest_ats_health_aware_permanent_board_failures():
    # 3+ unrelated 404s out of 87 Greenhouse boards -> still healthy minority, no outage.
    minority_counts = {
        "ats_boards": 15000,
        "ats_health": {
            "configured": 88,
            "succeeded": 85,
            "failed": 3,
            "by_ats": {
                "greenhouse": {"configured": 87, "succeeded": 84, "failed": 3, "jobs": 14900},
                "rippling": {"configured": 1, "succeeded": 1, "failed": 0, "jobs": 100},
            },
        },
        "warnings": [
            "greenhouse/a -> HTTP 404",
            "greenhouse/b -> HTTP 404",
            "greenhouse/c -> HTTP 404",
        ],
    }
    assert digest.has_http_failure(minority_counts) is False
    subj, html_doc = digest.build([], scanned=15000, candidates=0, stats={}, source_counts=minority_counts)
    assert subj.startswith("No new matches today")
    assert "python -m jobhunt check-boards" in html_doc

    # 2/2 Greenhouse boards failing (succeeded == 0) -> provider outage even if Lever succeeded.
    provider_outage = {
        "ats_boards": 500,
        "ats_health": {
            "configured": 12,
            "succeeded": 10,
            "failed": 2,
            "by_ats": {
                "greenhouse": {"configured": 2, "succeeded": 0, "failed": 2, "jobs": 0},
                "lever": {"configured": 10, "succeeded": 10, "failed": 0, "jobs": 500},
            },
        },
        "warnings": ["greenhouse/a -> HTTP 404", "greenhouse/b -> HTTP 404"],
    }
    assert digest.has_http_failure(provider_outage) is True

    # Multiple expired detail 404s on a live ATS provider never trigger Search incomplete.
    detail_404s = {
        "ats_boards": 500,
        "ats_health": {
            "configured": 2,
            "succeeded": 2,
            "failed": 0,
            "by_ats": {"smartrecruiters": {"configured": 2, "succeeded": 2, "failed": 0, "jobs": 500}},
        },
        "warnings": [f"smartrecruiters/wise/{i} details -> HTTP 404" for i in range(5)],
    }
    assert digest.has_http_failure(detail_404s) is False

    # Single non-JSON HTML landing page on healthy provider warns without outage; 0 succeeded fails.
    html_single = {
        "ats_boards": 300,
        "ats_health": {
            "configured": 3,
            "succeeded": 2,
            "failed": 1,
            "by_ats": {"recruitee": {"configured": 3, "succeeded": 2, "failed": 1, "jobs": 300}},
        },
        "warnings": ["recruitee/stale -> non-JSON response (HTTP 200)"],
    }
    assert digest.has_http_failure(html_single) is False
    html_all_dead = {
        "ats_boards": 300,
        "ats_health": {
            "configured": 3,
            "succeeded": 2,
            "failed": 1,
            "by_ats": {
                "recruitee": {"configured": 1, "succeeded": 0, "failed": 1, "jobs": 0},
                "greenhouse": {"configured": 2, "succeeded": 2, "failed": 0, "jobs": 300},
            },
        },
        "warnings": ["recruitee/stale -> non-JSON response (HTTP 200)"],
    }
    assert digest.has_http_failure(html_all_dead) is True
