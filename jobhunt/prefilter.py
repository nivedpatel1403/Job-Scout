"""Deterministic filter that runs BEFORE any LLM call.

This is the whole cost story: ~2000 raw jobs -> ~40 candidates for ~0 rupees,
so Claude only ever reads jobs that already passed title + location + freshness.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .fetch import Job

REMOTE_HINTS = ("remote", "anywhere", "work from home", "wfh")
GLOBAL_REMOTE_WORDS = {"remote", "global", "globally", "worldwide", "anywhere",
                       "work", "from", "home", "wfh", "fully", "international"}


def _any_match(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def _parse_date(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    v = value.strip().replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.fromisoformat(v) if fmt is None else datetime.strptime(v, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _extract_from_text(text: str) -> float | None:
    if not text or not text.strip():
        return None

    if re.search(r"\b(?:no\s+stipend|without\s+stipend|zero\s+stipend)\b", text, re.IGNORECASE):
        return 0.0
    cleaned = re.sub(r"\bpaid\s*(?:/|\s+or\s+)\s*unpaid\b", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(?:not|non)\s+(?:an?\s+)?unpaid\b", "", cleaned, flags=re.IGNORECASE)
    if re.search(r"\bunpaid\b", cleaned, re.IGNORECASE):
        return 0.0

    # 1. LPA / Lakhs per annum (e.g. 4.8 LPA -> 40,000/month; 3.6 LPA -> 30,000/month; 6 Lakhs -> 50,000/month)
    lpa_m = re.search(
        r"(?:(?:₹|rs\.?|inr)\s*)?(\d+(?:\.\d+)?)\s*(?:lpa\b|lakhs?(?:\s*(?:per\s*annum|p\.?a\.?|\/\s*year|\/\s*yr))?)",
        text, re.IGNORECASE)
    if lpa_m:
        return (float(lpa_m.group(1)) * 100000.0) / 12.0

    # 2. Annual INR (e.g. INR 480000 per annum, ₹ 3,60,000 p.a.)
    ann_m = re.search(
        r"(?:₹|rs\.?|inr)\s*(\d{1,3}(?:,\d{2,3})+|\d{5,})\s*(?:per\s*annum|p\.?a\.?|\/\s*year|\/\s*yr|\/\s*annum)\b",
        text, re.IGNORECASE)
    if ann_m:
        return float(ann_m.group(1).replace(",", "")) / 12.0

    # 3. Monthly compensation range (e.g. Stipend: 25,000 - 35,000 / month, 25k to 35k pm)
    # Must have explicit compensation indicators (stipend/salary prefix, currency, 'k', or /month)
    # and numbers must not be confused with duration (3 - 6 months) or experience (1 - 3 years).
    range_candidates = []
    for m in re.finditer(
        r"(?:(?:\bstipend\b|\bsalary\b)\s*[:\-]?)?\s*(?:₹|rs\.?|inr)?\s*(\d+[\d,]*)\s*(k)?\s*(?:-|–|to)\s*(?:₹|rs\.?|inr)?\s*(\d+[\d,]*)\s*(k)?\s*(?:inr)?\s*(?:\/|\s*per)?\s*(?:month|mo\b|pm\b)?",
        text, re.IGNORECASE):
        has_label = bool(re.search(r"\b(stipend|salary)\b", m.group(0), re.IGNORECASE))
        has_cur = bool(re.search(r"(?:₹|rs\.?|inr)", m.group(0), re.IGNORECASE))
        has_freq = bool(re.search(r"(?:\/|\s*per)\s*(?:month|mo\b|pm\b)|\bpm\b", m.group(0), re.IGNORECASE))
        k1 = m.group(2) is not None
        k2 = m.group(4) is not None

        if has_label or has_cur or has_freq or k1 or k2:
            val1 = float(m.group(1).replace(",", ""))
            val2 = float(m.group(3).replace(",", ""))

            if k1 or (k2 and val1 < 100):
                val1 *= 1000.0
            if k2:
                val2 *= 1000.0

            if val1 >= 1000.0 or val2 >= 1000.0:
                range_candidates.append(max(val1, val2))

    if range_candidates:
        return max(range_candidates)

    # 4. Stipend with explicit label (e.g. "Stipend: ₹30,000", "Stipend: 35k", "Stipend of 30,000 INR")
    # Strictly connect label with delimiter/currency to avoid matching random words ("Top 30 students")
    stipend_label_m = re.search(
        r"\bstipend\b\s*(?:of|is|:|-)?\s*(?:₹|rs\.?|inr)?\s*(\d+[\d,]*(?:\.\d+)?)\s*(k\b)?(?:\s*(?:inr|rs\.?))?\s*(?:\/|\s*per)?\s*(?:month|mo\b|pm\b)?",
        text, re.IGNORECASE)
    if stipend_label_m:
        val = float(stipend_label_m.group(1).replace(",", ""))
        if stipend_label_m.group(2):
            val *= 1000.0
        if val >= 1000.0:
            return val

    # 5. Explicit monthly currency: "₹30,000 / month", "Rs. 40,000 pm", "INR 50,000 per month"
    monthly_cur_m = re.search(
        r"(?:₹|rs\.?|inr)\s*(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:\/|\s*per)?\s*(?:month|mo\b|pm\b)",
        text, re.IGNORECASE)
    if monthly_cur_m:
        val = float(monthly_cur_m.group(1).replace(",", ""))
        if monthly_cur_m.group(2):
            val *= 1000.0
        if val >= 1000.0:
            return val

    # 6. Explicit monthly rate with 'k' or amount >= 1000: "35k/month", "35000 / month"
    # Bare numbers < 100 without 'k' (e.g. "30 per month") are non-compensation counts.
    monthly_num_m = re.search(
        r"\b(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:\/|\s*per)\s*(?:month|mo\b|pm\b)",
        text, re.IGNORECASE)
    if monthly_num_m:
        val = float(monthly_num_m.group(1).replace(",", ""))
        if monthly_num_m.group(2):
            val *= 1000.0
        if val >= 1000.0:
            return val

    return None


def extract_stipend(salary: str | None, description: str | None) -> float | None:
    """Parse monthly stipend amount in INR from compensation summary or JD text."""
    # Prioritize dedicated ATS salary field before scanning full JD text.
    if salary and salary.strip():
        val = _extract_from_text(salary)
        if val is not None:
            return val
    if description and description.strip():
        return _extract_from_text(description)
    return None


def prefilter(jobs: list[Job], cfg: dict) -> list[Job]:
    inc = cfg.get("include_titles") or [r"."]
    exc = cfg.get("exclude_titles") or []
    locs = [l.lower() for l in (cfg.get("locations") or [])]
    allow_remote = bool(cfg.get("allow_remote", True))
    max_age_raw = cfg.get("max_age_days")
    try:
        max_age = float(max_age_raw) if max_age_raw is not None else None
    except (ValueError, TypeError):
        max_age = None
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age) if max_age is not None and max_age > 0 else None

    internship_only = bool(cfg.get("internship_only", False))
    min_stipend_raw = cfg.get("min_stipend")
    try:
        min_stipend = float(min_stipend_raw) if min_stipend_raw is not None else None
    except (ValueError, TypeError):
        min_stipend = None
    require_min_stipend = bool(cfg.get("require_min_stipend", False))

    kept, stats = [], {"title": 0, "location": 0, "age": 0}
    for j in jobs:
        title = j.title or ""

        if internship_only and not re.search(r"\b(intern(?:ship)?|trainee|apprentice)\b", title, re.IGNORECASE):
            stats["title"] += 1
            continue

        if not _any_match(inc, title) or (exc and _any_match(exc, title)):
            stats["title"] += 1
            continue

        if locs:
            location = (j.location or "").lower().strip()
            local = any(re.search(r"(?<!\w)" + re.escape(l) + r"(?!\w)", location) for l in locs)
            remote = any(h in location or h in title.lower() for h in REMOTE_HINTS)
            location_words = set(re.findall(r"[a-z]+", location))
            # A foreign country named alongside "remote" is still a country
            # restriction. Accept the configured region or unrestricted remote.
            unrestricted = not location_words or location_words <= GLOBAL_REMOTE_WORDS
            if not local and not (allow_remote and remote and unrestricted):
                stats["location"] += 1
                continue

        if cutoff:
            posted = _parse_date(j.posted_at)
            if posted and posted < cutoff:
                stats["age"] += 1
                continue

        if min_stipend is not None:
            stipend = extract_stipend(j.salary, j.description)
            if stipend is not None:
                if stipend <= min_stipend:
                    stats["stipend"] = stats.get("stipend", 0) + 1
                    continue
                if not j.salary or extract_stipend(j.salary, None) is None:
                    j.salary = f"₹{int(stipend):,}/mo"
            elif require_min_stipend:
                stats["stipend"] = stats.get("stipend", 0) + 1
                continue

        kept.append(j)

    drop_info = f"title={stats['title']} location={stats['location']} stale={stats['age']}"
    if "stipend" in stats:
        drop_info += f" stipend={stats['stipend']}"
    print(f"  prefilter: {len(jobs)} -> {len(kept)} (dropped {drop_info})")
    return kept
