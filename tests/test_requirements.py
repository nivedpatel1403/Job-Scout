"""Regression tests for requirement heading/optional-section extraction."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt.requirements import extract_requirements


def test_jfrog_desired_skills_and_must_have_subheading():
    jd = """
    About the Role
    Build security automation tools for global teams.

    Desired Skills and Experience
    Must have
    - 1-2 years of experience in Python and Linux systems administration
    - Familiarity with Docker containers and CI/CD pipelines
    Good to have
    - Prior contributions to open-source security scanners
    """
    reqs = extract_requirements(jd)
    assert reqs == [
        "- 1-2 years of experience in Python and Linux systems administration",
        "- Familiarity with Docker containers and CI/CD pipelines",
    ]


def test_truefoundry_must_have_qualifications_stops_before_good_to_have():
    jd = """
    Must-Have Qualifications
    - Strong fundamentals in Python, Go, or TypeScript backend services
    - Experience designing REST APIs and working with PostgreSQL
    Good to Have
    - Kubernetes operator development experience
    """
    reqs = extract_requirements(jd)
    assert len(reqs) == 2
    assert any("PostgreSQL" in r for r in reqs)
    assert not any("Kubernetes" in r for r in reqs)


def test_gitlab_curly_apostrophe_and_helpful_not_required_line():
    jd = """
    What you’ll bring
    - Experience writing backend services in Ruby or Go
    - Helpful, but not required: experience with GraphQL APIs
    You don't have to match every listed requirement exactly to be considered.

    About the team
    The Threat Research group studies emerging software vulnerabilities.

    How GitLab Supports Full-Time Employees
    Flexible Paid Time Off and parental leave benefits for all employees.
    """
    reqs = extract_requirements(jd)
    assert reqs == ["- Experience writing backend services in Ruby or Go"]


def test_bureau_skips_must_have_and_stops_at_good_to_have_and_culture():
    jd = """
    About the Role: Security Research Engineer, Android
    Reverse engineer mobile attack chains and harden runtime protections.

    What You'll Bring
    Must have
    - 3-7 years in Android security, reverse engineering, or malware analysis.
    - Deep working knowledge of Android internals: ART, JNI, Binder, system services.
    Good to have
    - Experience building or breaking commercial app shielding or RASP products.
    OUR CULTURE
    - We hire self-motivated people and get out of their way
    COMPENSATION
    - Competitive salary + potential equity
    """
    reqs = extract_requirements(jd)
    assert len(reqs) == 2
    assert "Must have" not in reqs
    assert not any("RASP products" in r for r in reqs)
    assert not any("self-motivated" in r for r in reqs)
    assert not any("Competitive salary" in r for r in reqs)


def test_smartsheet_you_have_stops_before_nice_to_have_and_company_footer():
    jd = """
    You Will:
    Contribute to the entire development life cycle from concept to release.

    You Have:
    3-4 years Experience with Java Full Stack
    Experience with Object Oriented design

    Nice to Have:
    Experience with DynamoDB and other non relational databases

    Get to Know Us:
    At Smartsheet, your ideas are heard and your potential is supported.
    """
    reqs = extract_requirements(jd)
    assert reqs == [
        "3-4 years Experience with Java Full Stack",
        "Experience with Object Oriented design",
    ]


def test_compound_optional_heading_stops_extraction():
    jd = """
    Requirements
    - Solid foundation in distributed systems and SQL databases
    Preferred / Good to Have
    - Exposure to Apache Kafka or stream processing pipelines
    """
    reqs = extract_requirements(jd)
    assert reqs == ["- Solid foundation in distributed systems and SQL databases"]


def test_broad_end_headings_do_not_block_later_requirements_section():
    jd = """
    What We're Looking For
    - Strong computer science fundamentals and debugging instincts

    Why Join Us
    We move fast and ship tooling used by thousands of developers.

    About the Role
    You will partner closely with product and infrastructure engineers.

    Required Skills
    - Experience building RESTful services in Python or FastAPI
    - Why reliability matters should not stop bullets from being kept

    Nice to Have
    - Prior work on observability pipelines
    """
    reqs = extract_requirements(jd)
    assert "- Strong computer science fundamentals and debugging instincts" in reqs
    assert "- Experience building RESTful services in Python or FastAPI" in reqs
    assert "- Why reliability matters should not stop bullets from being kept" in reqs
    assert not any("move fast" in r for r in reqs)
    assert not any("partner closely" in r for r in reqs)
    assert not any("observability" in r for r in reqs)


def test_fallback_ignores_bare_headings_and_not_required_lines():
    jd = """
    Must have
    Helpful, but not required: familiarity with Terraform and AWS Lambda.
    This is a 6-month onsite internship in Bangalore.
    Candidates must be available full-time from June to December.
    """
    reqs = extract_requirements(jd)
    assert "Must have" not in reqs
    assert not any("not required" in r for r in reqs)
    assert "This is a 6-month onsite internship in Bangalore." in reqs
    assert "Candidates must be available full-time from June to December." in reqs
