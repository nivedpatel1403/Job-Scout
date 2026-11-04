"""Extract the posting's actual requirements, rather than model-picked snippets."""
from __future__ import annotations

import re

SPECIFIC_HEADINGS = re.compile(
    r"^(minimum requirements|required skills(?: and experience)?|requirements|qualifications|"
    r"what it takes|what we.re looking for|what you.ll need|what you bring)\s*[:?]?$", re.IGNORECASE)
GENERAL_HEADINGS = re.compile(r"^(who you are|about you)\s*[:?]?$", re.IGNORECASE)
END_HEADINGS = re.compile(
    r"^(preferred qualifications|nice to have|bonus(?: points)?|even better if you have|"
    r"what you.ll gain|why (?:join|enterpret)|perks|benefits.*|what we value|equal opportunities|"
    r"what you.ll do|responsibilities)\s*[:?]?$", re.IGNORECASE)


def extract_requirements(description: str | None) -> list[str]:
    if not description:
        return []
    lines = [line.strip() for line in description.splitlines() if line.strip()]
    start = next((i for i, line in enumerate(lines) if SPECIFIC_HEADINGS.fullmatch(line)), None)
    if start is None:
        start = next((i for i, line in enumerate(lines) if GENERAL_HEADINGS.fullmatch(line)), None)
    if start is not None:
        result = []
        for line in lines[start + 1:]:
            if END_HEADINGS.fullmatch(line) or SPECIFIC_HEADINGS.fullmatch(line):
                break
            if 15 <= len(line) <= 1600:
                result.append(line)
        return list(dict.fromkeys(result))[:10]
    # Some internship pages have no requirements heading, but put their
    # availability restriction prominently in the introduction.
    return list(dict.fromkeys(line for line in lines if len(line) <= 1600 and (
        re.search(r"\b(must|required|at least|available full.time|please apply only if)\b", line, re.IGNORECASE)
        or re.search(r"^This is a .*internship", line, re.IGNORECASE)
    )))[:10]
