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

    kept, stats = [], {"title": 0, "location": 0, "age": 0}
    for j in jobs:
        title = j.title or ""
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

        kept.append(j)

    print(f"  prefilter: {len(jobs)} -> {len(kept)} "
          f"(dropped title={stats['title']} location={stats['location']} stale={stats['age']})")
    return kept
