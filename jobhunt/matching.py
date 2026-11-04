"""Order a limited screening run around the candidate's actual target roles."""
from __future__ import annotations

import re
from collections import defaultdict, deque

from .fetch import Job


def prioritize(jobs: list[Job], profile: dict) -> list[Job]:
    targets = profile.get("target_titles") or []
    if not targets:
        return jobs
    target_words = [set(re.findall(r"[a-z]+", title.lower())) for title in targets]
    seeking_internship = profile.get("seniority", "").lower() == "intern"

    def priority(job):
        title = job.title.lower()
        internship = bool(re.search(r"\b(intern(?:ship)?|trainee|apprentice)\b", title))
        graduate = bool(re.search(r"\b(new[ -]?grad|graduate|junior|entry[ -]level)\b", title))
        band = (0 if internship else 1 if graduate else 2) if seeking_internship else 0
        words = set(re.findall(r"[a-z]+", title))
        similarity = max(len(words & target) / max(len(words | target), 1) for target in target_words)
        return band, -similarity

    # Within each career level, give each company a turn before taking its
    # second role. The cost cap must not turn into a first-company-only search.
    bands: defaultdict[int, list[Job]] = defaultdict(list)
    for job in sorted(jobs, key=priority):
        bands[priority(job)[0]].append(job)
    result = []
    for band in sorted(bands):
        companies: defaultdict[str, deque[Job]] = defaultdict(deque)
        for job in bands[band]:
            companies[job.company].append(job)
        while companies:
            for company in list(companies):
                result.append(companies[company].popleft())
                if not companies[company]:
                    del companies[company]
    return result
