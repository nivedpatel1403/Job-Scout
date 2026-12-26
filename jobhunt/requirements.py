"""Extract the posting's actual requirements, rather than model-picked snippets."""
from __future__ import annotations

import re

_BULLET_PREFIX = re.compile(r"^(?:[-•◦▪]|\d+[.)])\s+")
_STAR_BULLET = re.compile(r"^\*\s+")
_TRANSLATE_QUOTES = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
})

SPECIFIC_HEADINGS = re.compile(
    r"^(?:minimum requirements|required skills(?: and experience)?|requirements|qualifications|"
    r"what it takes|what we're looking for|what you'll need|what you(?:'ll| will)? bring|"
    r"must[- ]have(?: qualifications| skills(?: and experience)?| requirements)?|"
    r"(?:required|minimum|basic|mandatory|essential|core) (?:qualifications|skills(?: and experience)?|requirements|experience)|"
    r"desired skills(?: and experience)?|(?:what )?you have|"
    r"skills (?:and )?(?:requirements|qualifications)|"
    r"experience (?:and )?(?:skills|requirements)|eligibility(?: criteria)?)$",
    re.IGNORECASE,
)
GENERAL_HEADINGS = re.compile(
    r"^(?:who you are|about you|ideal candidate|(?:the )?candidate(?: profile)?|"
    r"your (?:profile|background))$",
    re.IGNORECASE,
)
SUBHEADING_LABELS = re.compile(
    r"^(?:must[- ]haves?|required|mandatory|minimum|core requirements)$",
    re.IGNORECASE,
)
END_HEADINGS = re.compile(
    r"^(?:"
    r"(?:preferred|optional|bonus|desirable|good to have|great to have|nice to have|plus)"
    r"(?:\s*[/,|&]\s*(?:preferred|optional|bonus|desirable|good to have|great to have|nice to have|plus|skills|qualifications))*|"
    r"(?:preferred|desired|bonus|optional) (?:qualifications|skills(?: and experience)?|requirements|experience|background)|"
    r"even better if you have|bonus points|pluses|a plus if|helpful,? but not required|"
    r"what you(?:'ll| will) (?:do|be doing|gain)|responsibilities|your responsibilities|key responsibilities|"
    r"about (?:us|the (?:role|team|company|opportunity)|our (?:company|team))(?:\s*[:\-–—].*)?|"
    r"why (?:join(?:\s+(?:us|our team|the team))?|work (?:here|with us|for us)|us|enterpret|[a-z0-9][a-z0-9 &.'-]{1,30})|"
    r"our (?:culture|values|benefits)|culture|compensation(?:\s*(?:&|and)\s*benefits)?|"
    r"perks(?:\s*(?:&|and)\s*benefits)?|benefits.*|"
    r"what we (?:offer|value)|how .+ supports .+|get to know us|"
    r"equal opportunit.*|country hiring guidelines|privacy policy|how to apply"
    r")$",
    re.IGNORECASE,
)
_INLINE_OPTIONAL = re.compile(
    r"^(?:[-*•]\s*)?(?:helpful,?\s+but\s+not\s+required|optional|bonus|nice\s+to\s+have|preferred)\s*[:\-–—]",
    re.IGNORECASE,
)
_BOILERPLATE_ENCOURAGEMENT = re.compile(
    r"\b(?:you don['’]t have to match every listed requirement|"
    r"many successful candidates do not meet every single requirement)\b",
    re.IGNORECASE,
)


def _normalize_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 80:
        return None
    if _BULLET_PREFIX.match(stripped) or _STAR_BULLET.match(stripped):
        return None
    if stripped.endswith("."):
        return None
    cleaned = stripped.translate(_TRANSLATE_QUOTES)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned)
    cleaned = cleaned.strip().strip("*_").strip()
    cleaned = re.sub(r"\s*[:?]+\s*$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or None


def _is_any_heading(line: str) -> bool:
    heading = _normalize_heading(line)
    if not heading:
        return False
    return bool(
        SPECIFIC_HEADINGS.fullmatch(heading)
        or GENERAL_HEADINGS.fullmatch(heading)
        or SUBHEADING_LABELS.fullmatch(heading)
        or END_HEADINGS.fullmatch(heading)
    )


def extract_requirements(description: str | None) -> list[str]:
    if not description:
        return []
    lines = [line.strip() for line in description.splitlines() if line.strip()]
    has_specific = any(
        (heading := _normalize_heading(line)) and SPECIFIC_HEADINGS.fullmatch(heading)
        for line in lines
    )
    start_headings = SPECIFIC_HEADINGS if has_specific else GENERAL_HEADINGS
    has_any_section = has_specific or any(
        (heading := _normalize_heading(line)) and GENERAL_HEADINGS.fullmatch(heading)
        for line in lines
    )

    if has_any_section:
        result: list[str] = []
        collecting = False
        for line in lines:
            heading = _normalize_heading(line)
            if heading:
                # Check END_HEADINGS first so optional headings like "Preferred
                # Qualifications" never turn collection on. Pause collection
                # instead of breaking so a later requirements section is kept.
                if END_HEADINGS.fullmatch(heading):
                    collecting = False
                    continue
                if start_headings.fullmatch(heading):
                    collecting = True
                    continue
                if collecting and SUBHEADING_LABELS.fullmatch(heading):
                    continue
            if not collecting:
                continue
            if _INLINE_OPTIONAL.search(line) or _BOILERPLATE_ENCOURAGEMENT.search(line):
                continue
            if 15 <= len(line) <= 1600:
                result.append(line)
        return list(dict.fromkeys(result))[:10]

    # Some internship pages have no requirements heading, but put their
    # availability restriction prominently in the introduction.
    return list(dict.fromkeys(
        line for line in lines
        if 15 <= len(line) <= 1600
        and not _is_any_heading(line)
        and not _INLINE_OPTIONAL.search(line)
        and not _BOILERPLATE_ENCOURAGEMENT.search(line)
        and not re.search(r"\bnot required\b", line, re.IGNORECASE)
        and (
            re.search(r"\b(must|required|at least|available full.time|please apply only if)\b", line, re.IGNORECASE)
            or re.search(r"^This is a .*internship", line, re.IGNORECASE)
        )
    ))[:10]
