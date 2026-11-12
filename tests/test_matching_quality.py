"""Recommendation checks: eligibility, evidence, coverage and honest output."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import digest, llm
from jobhunt.fetch import Job
from jobhunt.matching import prioritize
from jobhunt.prefilter import prefilter
from jobhunt.providers import Provider

PROFILE = {"years_experience": 0.5, "education": "B.E. Computer Science, expected July 2027",
           "core_skills": ["Python"], "seniority": "intern",
           "target_titles": ["Software Engineer Intern", "Security Engineer Intern"]}


def job(i=0, title="Software Engineer Intern", location="Bengaluru", company="Acme", description="Python required"):
    return Job(f"test:{company}:{i}", "test", company, title, location,
               "https://example.invalid", description)


class Reply(Provider):
    def __init__(self, result):
        self.result = result
        self.user = ""
    def complete(self, model, system, user, max_tokens, json_mode=False):
        self.user = user
        return json.dumps(self.result)


def result(candidate, score=9, eligibility="eligible", requirement="Python required",
           field="core_skills", candidate_evidence="Python", verdict="meets"):
    return {"job_id": candidate.job_id, "score": score, "reason": "checked",
            "eligibility": eligibility, "evidence": [{"requirement": requirement,
                "profile_field": field, "candidate_evidence": candidate_evidence, "verdict": verdict}]}


@pytest.mark.parametrize("location,accepted", [
    ("Remote - USA", False), ("US-Remote, Chicago", False),
    ("Remote in Canada", False), ("Remote - Mexico", False),
    ("Remote - Poland", False), ("Remote - India", True),
    ("Bengaluru, India", True), ("Remote - Global", True),
    ("Worldwide Remote", True), ("Indianapolis", False),
])
def test_remote_country_restrictions_are_respected(location, accepted):
    candidate = job(location=location)
    kept = prefilter([candidate], {"locations": ["india", "bengaluru"], "allow_remote": True})
    assert bool(kept) is accepted


def test_distributed_systems_is_not_a_remote_location():
    candidate = job(title="Software Engineer, Distributed Systems", location="San Francisco")
    assert prefilter([candidate], {"locations": ["india"], "allow_remote": True}) == []


def test_cost_cap_starts_with_internships_across_companies():
    jobs = [job(i, title="Backend Engineer", company="First") for i in range(20)]
    jobs += [job(20 + i, company="First") for i in range(4)]
    jobs += [job(30, title="Security Engineer Intern", company="Second"), job(31, company="Third")]
    first_three = prioritize(jobs, PROFILE)[:3]
    assert {j.company for j in first_three} == {"First", "Second", "Third"}
    assert all("Intern" in j.title for j in first_three)


@pytest.mark.parametrize("score", [None, "invalid", "NaN", "Infinity", True])
def test_invalid_scores_remain_retryable(score):
    candidate = job()
    llm.screen([candidate], PROFILE, provider=Reply([result(candidate, score=score)]), model="test")
    assert candidate.score is None


def test_only_exact_posting_and_profile_evidence_is_accepted():
    candidate = job()
    reply = result(candidate, candidate_evidence="Expert at Kubernetes")
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score is None
    reply = result(candidate, requirement="No degree required")
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score is None


def test_hard_requirements_after_intro_are_checked_and_limit_score():
    requirement = "At least 3 years of software engineering experience"
    candidate = job(description="Company introduction. " * 100 + "\n" + requirement)
    reply = result(candidate, eligibility="ineligible", requirement=requirement,
                   field="years_experience", candidate_evidence="0.5", verdict="gap")
    provider = Reply([reply])
    llm.screen([candidate], PROFILE, jd_chars=12000, provider=provider, model="test", require_evidence=True)
    assert requirement in provider.user
    assert candidate.score == 4


def test_education_is_not_compared_with_work_experience():
    requirement = "At least 1 year of university education"
    candidate = job(description=requirement)
    wrong = result(candidate, requirement=requirement, field="years_experience",
                   candidate_evidence="0.5", verdict="gap", eligibility="ineligible")
    llm.screen([candidate], PROFILE, provider=Reply([wrong]), model="test", require_evidence=True)
    assert candidate.score is None
    correct = result(candidate, requirement=requirement, field="education",
                     candidate_evidence=PROFILE["education"], verdict="unknown", eligibility="uncertain")
    llm.screen([candidate], PROFILE, provider=Reply([correct]), model="test", require_evidence=True)
    assert candidate.score == 7


def test_extra_work_experience_fact_does_not_discard_a_degree_match():
    """Regression: the model cited education:0 *and* years_experience:0 for a
    degree requirement. That used to raise and drop the job, which failed the
    whole run when it was the only new posting of the day."""
    requirement = "Bachelor's degree in computer science required"
    candidate = job(description=requirement)
    reply = {"job_id": candidate.job_id, "score": 8, "reason": "degree fits",
             "eligibility": "eligible",
             "evidence": [{"requirement_id": 0,
                           "candidate_fact_ids": ["education:0", "years_experience:0"],
                           "verdict": "meets"}]}
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score == 8
    evidence = candidate.assessment["evidence"][0]
    assert evidence["profile_field"] == "education"
    assert evidence["candidate_evidence"] == PROFILE["education"]


def test_degree_requirement_backed_only_by_work_experience_is_uncertain():
    requirement = "Bachelor's degree in computer science required"
    candidate = job(description=requirement)
    reply = {"job_id": candidate.job_id, "score": 9, "reason": "fits",
             "eligibility": "eligible",
             "evidence": [{"requirement_id": 0,
                           "candidate_fact_ids": ["years_experience:0"],
                           "verdict": "meets"}]}
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score == 7
    assert candidate.assessment["evidence"][0]["verdict"] == "unknown"
    assert candidate.assessment["eligibility"] == "uncertain"


def test_draft_gaps_are_derived_from_checked_evidence():
    requirement = "Available full-time January to June 2027"
    candidate = job(description=requirement)
    assessment = result(candidate, eligibility="uncertain", requirement=requirement,
                        field="availability", candidate_evidence="", verdict="unknown")
    llm.screen([candidate], PROFILE, provider=Reply([assessment]), model="test", require_evidence=True)
    draft = {"fit_summary": "Projects match the role.", "tailored_bullets": ["Python project"],
             "cover_note": "I built a Python project.", "gaps": ["Only six months of university education"],
             "questions_to_ask": ["Can you confirm the dates?"]}
    llm.draft([candidate], PROFILE, provider=Reply(draft), model="test")
    assert len(candidate.draft["gaps"]) == 1
    assert requirement in candidate.draft["gaps"][0]
    assert "six months" not in candidate.draft["gaps"][0]
    _, doc = digest.build([candidate], 100, 20, {}, passed_filters=25, screened=10)
    assert "Conditional match" in doc
    assert "Requirement evidence" in doc
    assert "25 passed filters" in doc
    assert "20 available for review" in doc
    assert "10 scored this run" in doc


def test_malformed_draft_lists_are_not_rendered_as_characters():
    candidate = job()
    llm.draft([candidate], PROFILE, provider=Reply({"tailored_bullets": "Built APIs"}), model="test")
    assert candidate.draft["tailored_bullets"] == []
    assert not candidate.draft["cover_note"]


def test_specialized_skill_is_not_proven_by_generic_cybersecurity():
    candidate = job(description="Deep understanding of OWASP Top 10 required")
    reply = result(candidate, requirement=candidate.description,
                   candidate_evidence="Python", field="core_skills")
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.assessment["eligibility"] == "uncertain"
    assert candidate.assessment["evidence"][0]["verdict"] == "unknown"
    assert candidate.score == 7


def test_screen_cannot_ignore_an_inconvenient_requirement():
    candidate = job(description="Requirements\nPython required\nOWASP knowledge required\nPreferred qualifications\nCTF experience")
    reply = result(candidate)
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score is None


def test_unsupported_skills_array_is_not_accepted_as_evidence():
    candidate = job()
    reply = result(candidate, candidate_evidence='["Python"]')
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score is None


def test_third_person_cover_note_is_left_pending():
    candidate = job()
    llm.screen([candidate], PROFILE, provider=Reply([result(candidate)]), model="test", require_evidence=True)
    draft = {"fit_summary":"Relevant project", "tailored_bullets":["Python project"],
             "gaps":[], "cover_note":"This candidate has Python skills.", "questions_to_ask":["What is the schedule?"]}
    llm.draft([candidate], PROFILE, provider=Reply(draft), model="test")
    assert not any(candidate.draft.values())


def test_cited_skills_can_be_reordered_but_not_invented():
    profile = {**PROFILE, "core_skills": ["Python", "Java", "FastAPI"]}
    candidate = job()
    reply = result(candidate, candidate_evidence="FastAPI, Python")
    llm.screen([candidate], profile, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score == 9
    reply = result(candidate, candidate_evidence="FastAPI, Kubernetes")
    llm.screen([candidate], profile, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score is None


def test_missing_specialized_skill_is_unknown_not_a_proven_failure():
    candidate = job(description="Working knowledge of modern LLMs required")
    reply = result(candidate, requirement=candidate.description, candidate_evidence="Python",
                   verdict="gap", eligibility="ineligible")
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score == 7
    assert candidate.assessment["eligibility"] == "uncertain"


def test_fact_references_insert_original_evidence_without_model_paraphrases():
    candidate = job()
    reply = {"job_id":candidate.job_id, "score":9, "reason":"fits", "eligibility":"eligible",
             "evidence":[{"requirement_id":0, "candidate_fact_ids":["core_skills:0"], "verdict":"meets"}]}
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score == 9
    assert candidate.assessment["evidence"][0]["requirement"] == candidate.description
    assert candidate.assessment["evidence"][0]["candidate_evidence"] == "Python"


@pytest.mark.parametrize("key,value", [("requirement_id",99),("candidate_fact_ids",["invented:0"])])
def test_unknown_source_references_are_rejected(key,value):
    candidate = job()
    evidence = {"requirement_id":0, "candidate_fact_ids":["core_skills:0"], "verdict":"meets"}
    evidence[key] = value
    reply = {"job_id":candidate.job_id,"score":9,"reason":"fits","eligibility":"eligible","evidence":[evidence]}
    llm.screen([candidate], PROFILE, provider=Reply([reply]), model="test", require_evidence=True)
    assert candidate.score is None
