"""Fetch jobs from public ATS APIs. No auth, no scraping, no ToS risk."""
from __future__ import annotations

import concurrent.futures
import html
import math
import os
import re
import time
from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable
from urllib.parse import quote

import requests

UA = {"User-Agent": "jobhunt/1.0 (personal job search agent)"}
TIMEOUT = 20
GET_RETRY_ATTEMPTS = 3
RETRYABLE_GET_STATUSES = {500, 502, 503, 504}

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")
_NL = re.compile(r"\n{3,}")


def strip_html(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<\s*(br|/p|/div|/li|/h[1-6])\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = _TAG.sub(" ", text)
    text = html.unescape(text)
    text = _WS.sub(" ", text)
    text = _NL.sub("\n\n", text)
    return text.strip()


@dataclass
class Job:
    job_id: str          # stable global id for dedupe: "<ats>:<slug>:<id>"
    ats: str
    company: str
    title: str
    location: str
    url: str
    description: str
    posted_at: str | None = None
    salary: str | None = None
    # filled in later by the pipeline
    score: float | None = None
    reason: str | None = None
    draft: dict[str, Any] = field(default_factory=dict)
    assessment: dict[str, Any] = field(default_factory=dict)
    employment_type: str | None = None
    location_restrictions: tuple[str, ...] = ()
    timezone_restrictions: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------
# Adapters. Each takes the raw JSON body and returns list[Job].
# Keeping parse separate from HTTP is what makes offline testing possible.
# --------------------------------------------------------------------------

def parse_greenhouse(slug: str, company: str, body: Any) -> list[Job]:
    out = []
    jobs_list = (body or {}).get("jobs", []) if isinstance(body, dict) else []
    for j in jobs_list:
        if not isinstance(j, dict):
            continue
        loc_obj = j.get("location")
        loc = (loc_obj.get("name") or "") if isinstance(loc_obj, dict) else ""
        out.append(Job(
            job_id=f"greenhouse:{slug}:{j.get('id')}",
            ats="greenhouse",
            company=company,
            title=(j.get("title") or "").strip(),
            location=loc.strip(),
            url=j.get("absolute_url") or "",
            description=strip_html(j.get("content")),
            posted_at=j.get("first_published") or j.get("updated_at"),
        ))
    return out


def parse_lever(slug: str, company: str, body: Any) -> list[Job]:
    out = []
    items = body if isinstance(body, list) else (body or {}).get("data", []) if isinstance(body, dict) else []
    for j in items:
        if not isinstance(j, dict):
            continue
        raw_cats = j.get("categories")
        cats: dict[str, Any] = raw_cats if isinstance(raw_cats, dict) else {}
        # Lever splits the JD across descriptionPlain + a `lists` array.
        chunks = [j.get("descriptionPlain") or strip_html(j.get("description"))]
        for lst in (j.get("lists") or []):
            if isinstance(lst, dict):
                chunks.append(str(lst.get("text") or ""))
                chunks.append(strip_html(lst.get("content")))
        chunks.append(j.get("additionalPlain") or strip_html(j.get("additional")))
        ts = j.get("createdAt")
        salary_range = j.get("salaryRange")
        salary = None
        if isinstance(salary_range, dict):
            salary = _format_salary(
                salary_range.get("min"),
                salary_range.get("max"),
                salary_range.get("currency"),
                salary_range.get("interval"),
            )
        elif isinstance(salary_range, str):
            salary = _as_str(salary_range) or None
        salary = (
            salary
            or _as_str(j.get("salaryDescriptionPlain"))
            or strip_html(j.get("salaryDescription"))
            or _as_str(j.get("salary"))
            or None
        )
        out.append(Job(
            job_id=f"lever:{slug}:{j.get('id')}",
            ats="lever",
            company=company,
            title=(j.get("text") or "").strip(),
            location=(cats.get("location") or "").strip(),
            url=j.get("hostedUrl") or j.get("applyUrl") or "",
            description="\n\n".join(c for c in chunks if c).strip(),
            posted_at=_epoch_to_date(ts),
            salary=salary,
            employment_type=_as_str(cats.get("commitment")) or None,
        ))
    return out


def parse_ashby(slug: str, company: str, body: Any) -> list[Job]:
    out = []
    jobs_list = (body or {}).get("jobs", []) if isinstance(body, dict) else []
    for j in jobs_list:
        if not isinstance(j, dict):
            continue
        if j.get("isListed") is False:
            continue
        raw_comp = j.get("compensation")
        comp: dict[str, Any] = raw_comp if isinstance(raw_comp, dict) else {}
        salary = None
        summary = comp.get("compensationTierSummary") or comp.get("summaryComponents")
        if isinstance(summary, str):
            salary = summary
        job_url = _as_str(j.get("jobUrl")) or _as_str(j.get("applyUrl"))
        posting_id = j.get("id")
        if posting_id is None or not str(posting_id).strip():
            posting_id = job_url
        if posting_id is None or not str(posting_id).strip():
            continue
        out.append(Job(
            job_id=f"ashby:{slug}:{str(posting_id).strip()}",
            ats="ashby",
            company=company,
            title=(j.get("title") or "").strip(),
            location=(j.get("location") or "").strip(),
            url=job_url,
            description=(j.get("descriptionPlain") or strip_html(j.get("descriptionHtml")) or "").strip(),
            posted_at=j.get("publishedAt"),
            salary=salary,
            employment_type=_as_str(j.get("employmentType")) or None,
        ))
    return out


# --------------------------------------------------------------------------
# Shared normalization helpers for expanded ATS, feed, and aggregator parsers.
# --------------------------------------------------------------------------

_GLOBAL_REMOTE_WORDS = {
    "remote", "global", "globally", "worldwide", "anywhere",
    "work", "from", "home", "wfh", "fully", "international",
}
_REMOTE_SYNONYM_ONLY = {
    "global", "globally", "worldwide", "anywhere", "fully", "international",
}
_REMOTE_HINTS = ("remote", "anywhere", "work from home", "wfh")
_REL_NUM_RE = re.compile(r"\b(\d+)\+?\s*(minute|hour|day|week|month)s?\s*ago\b")
_REL_ARTICLE_RE = re.compile(r"\b(?:a|an)\s+(minute|hour|day|week|month)\s+ago\b")


def _as_str(val: Any) -> str:
    return val.strip() if isinstance(val, str) else ""


def _parse_pos_num(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        num = float(val)
    elif isinstance(val, str):
        s = val.strip().replace(",", "")
        if not s:
            return None
        try:
            num = float(s)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(num) or num <= 0:
        return None
    return num


def _epoch_to_date(ts: Any) -> str | None:
    if ts is None or isinstance(ts, bool):
        return None
    if isinstance(ts, (int, float)):
        val = float(ts)
    elif isinstance(ts, str):
        s = ts.strip()
        if not s:
            return None
        try:
            val = float(s)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(val):
        return None
    if val > 1e11:
        val /= 1000.0
    try:
        dt = datetime.fromtimestamp(val, tz=timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None
    # Keep the posting time for the freshness cutoff. Date-only is still
    # correct (and backward compatible) for exact-midnight timestamps.
    if dt.hour == dt.minute == dt.second == 0:
        return dt.strftime("%Y-%m-%d")
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_posted_at(val: Any) -> str | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return _epoch_to_date(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        if re.fullmatch(r"\d+(?:\.\d+)?", s):
            return _epoch_to_date(s)
        return s
    return None


def _parse_relative_date(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s
    low = s.lower()
    now = datetime.now(timezone.utc)
    if low in ("just posted", "today", "just now") or "today" in low or "just posted" in low:
        return now.strftime("%Y-%m-%d")
    if "yesterday" in low:
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")

    m = _REL_NUM_RE.search(low)
    if m:
        try:
            n = int(m.group(1))
        except ValueError:
            return None
        unit = m.group(2)
    else:
        m2 = _REL_ARTICLE_RE.search(low)
        if not m2:
            return None
        n = 1
        unit = m2.group(1)

    try:
        if unit == "minute":
            delta = timedelta(minutes=n)
        elif unit == "hour":
            delta = timedelta(hours=n)
        elif unit == "day":
            delta = timedelta(days=n)
        elif unit == "week":
            delta = timedelta(days=7 * n)
        else:
            delta = timedelta(days=30 * n)
        return (now - delta).strftime("%Y-%m-%d")
    except (OverflowError, ValueError):
        return None


def _normalize_remote_location(raw: str, is_remote: bool = False) -> str:
    loc = raw.strip() if isinstance(raw, str) else ""
    if not loc:
        return "Remote" if is_remote else ""
    low = loc.lower()
    words = set(re.findall(r"[a-z]+", low))
    if words and "remote" not in low and words <= _REMOTE_SYNONYM_ONLY:
        return f"Remote ({loc})"
    has_remote_hint = any(h in low for h in _REMOTE_HINTS)
    if is_remote and not has_remote_hint:
        if not words or words <= _GLOBAL_REMOTE_WORDS:
            return f"Remote ({loc})"
        return f"{loc} (Remote)"
    return loc


def _format_salary(
    smin: Any,
    smax: Any,
    currency: Any = None,
    period: Any = None,
) -> str | None:
    lo = _parse_pos_num(smin)
    hi = _parse_pos_num(smax)
    if lo is None and hi is None:
        return None
    cur = _as_str(currency).upper()
    if cur == "INR":
        sym = "₹"
    elif cur == "USD":
        sym = "$"
    elif cur == "EUR":
        sym = "€"
    elif cur == "GBP":
        sym = "£"
    elif cur:
        sym = f"{cur} "
    else:
        sym = ""

    per = _as_str(period).upper()
    if per in ("YEAR", "YEARLY", "ANNUAL", "ANNUALLY", "YR", "PA", "P.A."):
        unit = "/yr"
    elif per in ("MONTH", "MONTHLY", "MO", "PM"):
        unit = "/mo"
    elif per in ("HOUR", "HOURLY", "HR"):
        unit = "/hr"
    elif per in ("WEEK", "WEEKLY", "WK"):
        unit = "/wk"
    elif per in ("FORTNIGHT", "FORTNIGHTLY", "BIWEEKLY", "2WEEK", "2-WEEK"):
        unit = "/fortnight"
    else:
        unit = ""

    if lo is not None and hi is not None and int(lo) != int(hi):
        if lo > hi:
            lo, hi = hi, lo
        return f"{sym}{int(lo):,} - {sym}{int(hi):,}{unit}"
    val = lo if lo is not None else hi
    return f"{sym}{int(val):,}{unit}"


def _get_ats_board_with_retry(session: Any, url: str, label: str) -> requests.Response:
    for attempt in range(1, GET_RETRY_ATTEMPTS + 1):
        try:
            response = session.get(url, headers=UA, timeout=TIMEOUT)
        except (requests.ConnectionError, requests.Timeout) as e:
            if attempt == GET_RETRY_ATTEMPTS:
                raise
            reason = type(e).__name__
        else:
            if response.status_code not in RETRYABLE_GET_STATUSES or attempt == GET_RETRY_ATTEMPTS:
                return response
            reason = f"HTTP {response.status_code}"
            response.close()

        delay = 2 ** (attempt - 1)
        print(f"  ! {label} {reason}; retrying in {delay}s "
              f"({attempt}/{GET_RETRY_ATTEMPTS - 1})")
        time.sleep(delay)
    raise RuntimeError(f"{label} request exhausted retries")


def _warn(msg: str, warnings: list[str] | None) -> None:
    print(f"  ! {msg}")
    if warnings is not None:
        warnings.append(msg)


def _safe_pos_int(val: Any, default: int) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        parsed = int(val)
        return parsed if parsed > 0 else default
    except (TypeError, ValueError):
        return default


def _max_age_cfg(cfg: Any) -> int | None:
    if not isinstance(cfg, dict):
        return None
    if "filters" in cfg:
        filters = cfg.get("filters") or {}
        raw = filters.get("max_age_days") if isinstance(filters, dict) else None
    else:
        raw = cfg.get("max_age_days")
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = int(raw)
        return val if val > 0 else None
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Extra ATS parsers (Workable, SmartRecruiters, Recruitee, Rippling).
# --------------------------------------------------------------------------

def parse_workable(slug: str, company: str, body: Any) -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("results") or body.get("jobs") or []
    if not isinstance(items, list):
        return out
    comp_name = _as_str(company) or _as_str(slug)
    slug_str = _as_str(slug)
    for j in items:
        if not isinstance(j, dict):
            continue
        raw_sc = j.get("shortcode")
        raw_id = j.get("id")
        sid = raw_sc if (raw_sc is not None and str(raw_sc).strip() != "") else raw_id
        if sid is None or str(sid).strip() == "":
            continue
        sid_str = str(sid).strip()

        loc_obj = j.get("location")
        loc_parts: list[str] = []
        telecommuting = bool(j.get("telecommuting"))
        if isinstance(loc_obj, dict):
            if loc_obj.get("telecommuting"):
                telecommuting = True
            for key in ("city", "region", "state", "country", "location_str"):
                val = _as_str(loc_obj.get(key))
                if val and val not in loc_parts:
                    loc_parts.append(val)
        elif isinstance(loc_obj, str) and loc_obj.strip():
            loc_parts.append(loc_obj.strip())
        if not loc_parts:
            for key in ("city", "state", "region", "country"):
                val = _as_str(j.get(key))
                if val and val not in loc_parts:
                    loc_parts.append(val)
        workplace = _as_str(j.get("workplace_type")).lower()
        is_remote = telecommuting or workplace == "remote"
        location = _normalize_remote_location(", ".join(loc_parts), is_remote=is_remote)

        has_sc = raw_sc is not None and str(raw_sc).strip() != ""
        default_url = f"https://apply.workable.com/{slug_str}/j/{sid_str}/" if has_sc and slug_str else ""
        url = (
            _as_str(j.get("url"))
            or _as_str(j.get("shortlink"))
            or _as_str(j.get("application_url"))
            or default_url
        )

        desc_main = _as_str(j.get("descriptionText")) or strip_html(j.get("description"))
        reqs = strip_html(j.get("requirements"))
        bens = strip_html(j.get("benefits"))
        description = "\n\n".join(c for c in (desc_main, reqs, bens) if c).strip()

        out.append(Job(
            job_id=f"workable:{slug_str}:{sid_str}",
            ats="workable",
            company=comp_name,
            title=_as_str(j.get("title")),
            location=location,
            url=url,
            description=description,
            posted_at=_normalize_posted_at(j.get("published_on") or j.get("created_at")),
            salary=_as_str(j.get("salary")) or None,
        ))
    return out


def _smartrecruiters_description(j: dict) -> str:
    desc_chunks: list[str] = []
    job_ad = j.get("jobAd")
    if isinstance(job_ad, dict):
        sections = job_ad.get("sections")
        if isinstance(sections, dict):
            for sec in sections.values():
                if isinstance(sec, dict):
                    txt = strip_html(sec.get("text"))
                    if txt:
                        desc_chunks.append(txt)
    if not desc_chunks:
        fallback_desc = strip_html(j.get("description"))
        if fallback_desc:
            desc_chunks.append(fallback_desc)
    return "\n\n".join(desc_chunks).strip()


def parse_smartrecruiters(slug: str, company: str, body: Any) -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("content") or []
    if not isinstance(items, list):
        return out
    comp_name = _as_str(company) or _as_str(slug)
    slug_str = _as_str(slug)
    for j in items:
        if not isinstance(j, dict):
            continue
        jid = j.get("id")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()

        loc_obj = j.get("location")
        is_remote = False
        raw_loc = ""
        if isinstance(loc_obj, dict):
            is_remote = bool(loc_obj.get("remote"))
            city = _as_str(loc_obj.get("city"))
            region = _as_str(loc_obj.get("region"))
            country = _as_str(loc_obj.get("country"))
            if country.lower() == "in":
                country = "India"
            parts: list[str] = []
            for p in (city, region, country):
                if p and p not in parts:
                    parts.append(p)
            raw_loc = ", ".join(parts)
        elif isinstance(loc_obj, str):
            raw_loc = loc_obj.strip()
        location = _normalize_remote_location(raw_loc, is_remote=is_remote)

        default_url = f"https://jobs.smartrecruiters.com/{slug_str}/{jid_str}" if slug_str else ""
        url = _as_str(j.get("applyUrl")) or _as_str(j.get("url")) or default_url

        out.append(Job(
            job_id=f"smartrecruiters:{slug_str}:{jid_str}",
            ats="smartrecruiters",
            company=comp_name,
            title=_as_str(j.get("name")) or _as_str(j.get("title")),
            location=location,
            url=url,
            description=_smartrecruiters_description(j),
            posted_at=_normalize_posted_at(j.get("releasedDate")),
            salary=_as_str(j.get("salary")) or None,
        ))
    return out


def parse_recruitee(slug: str, company: str, body: Any) -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("offers") or []
    if not isinstance(items, list):
        return out
    comp_name = _as_str(company) or _as_str(slug)
    slug_str = _as_str(slug)
    for j in items:
        if not isinstance(j, dict):
            continue
        jid = j.get("id")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()

        loc_parts: list[str] = []
        locs = j.get("locations")
        if isinstance(locs, list):
            for item in locs:
                if isinstance(item, dict):
                    name = _as_str(item.get("name"))
                    if not name:
                        sub = [
                            _as_str(item.get("city")),
                            _as_str(item.get("state")),
                            _as_str(item.get("country")),
                        ]
                        name = ", ".join(p for p in sub if p)
                    if name and name not in loc_parts:
                        loc_parts.append(name)
                elif isinstance(item, str) and item.strip():
                    if item.strip() not in loc_parts:
                        loc_parts.append(item.strip())
        if not loc_parts:
            loc_str = _as_str(j.get("location"))
            if loc_str:
                loc_parts.append(loc_str)
            else:
                for key in ("city", "state", "country"):
                    val = _as_str(j.get(key))
                    if val and val not in loc_parts:
                        loc_parts.append(val)
        sep = "; " if len(loc_parts) > 1 and any("," in p for p in loc_parts) else ", "
        raw_loc = sep.join(loc_parts)
        workplace = _as_str(j.get("workplace_type")).lower()
        is_remote = bool(j.get("remote")) or workplace == "remote"
        location = _normalize_remote_location(raw_loc, is_remote=is_remote)

        url = (
            _as_str(j.get("careers_url"))
            or _as_str(j.get("url"))
            or _as_str(j.get("careers_apply_url"))
        )
        description = "\n\n".join(
            c for c in (strip_html(j.get("description")), strip_html(j.get("requirements"))) if c
        ).strip()

        salary = _as_str(j.get("salary")) or _format_salary(
            j.get("min_salary"),
            j.get("max_salary"),
            j.get("salary_currency"),
            j.get("salary_period"),
        )

        out.append(Job(
            job_id=f"recruitee:{slug_str}:{jid_str}",
            ats="recruitee",
            company=comp_name,
            title=_as_str(j.get("title")),
            location=location,
            url=url,
            description=description,
            posted_at=_normalize_posted_at(j.get("published_at") or j.get("created_at")),
            salary=salary,
        ))
    return out


def _rippling_location(j: dict) -> str:
    parts: list[str] = []
    locs = j.get("workLocations")
    if isinstance(locs, list):
        for loc in locs:
            if isinstance(loc, str) and loc.strip():
                parts.append(loc.strip())
            elif isinstance(loc, dict):
                txt = _as_str(loc.get("label")) or _as_str(loc.get("name")) or _as_str(loc.get("id"))
                if txt:
                    parts.append(txt)
    if not parts:
        wl = j.get("workLocation")
        if isinstance(wl, dict):
            txt = _as_str(wl.get("label")) or _as_str(wl.get("name")) or _as_str(wl.get("id"))
            if txt:
                parts.append(txt)
        elif isinstance(wl, str) and wl.strip():
            parts.append(wl.strip())
    deduped = list(dict.fromkeys(parts))
    return _normalize_remote_location(
        ", ".join(deduped),
        is_remote=bool(j.get("remote") or j.get("isRemote")),
    )


def _rippling_description(j: dict) -> str:
    desc = j.get("description")
    if isinstance(desc, str):
        return strip_html(desc)
    if not isinstance(desc, dict):
        return ""
    chunks: list[str] = []
    seen_keys: set[str] = set()
    for key in ("role", "responsibilities", "qualifications", "requirements", "company"):
        if key in desc:
            seen_keys.add(key)
            txt = strip_html(desc.get(key))
            if txt:
                chunks.append(txt)
    for key, val in desc.items():
        if key in seen_keys:
            continue
        txt = strip_html(val)
        if txt:
            chunks.append(txt)
    return "\n\n".join(chunks).strip()


def _rippling_employment_type(j: dict) -> str | None:
    emp = j.get("employmentType")
    if isinstance(emp, dict):
        return _as_str(emp.get("id")) or _as_str(emp.get("label")) or _as_str(emp.get("name")) or None
    if isinstance(emp, str):
        return _as_str(emp) or None
    return None


def _rippling_salary(j: dict) -> str | None:
    raw_pay = j.get("payRangeDetails")
    items = [raw_pay] if isinstance(raw_pay, dict) else (raw_pay if isinstance(raw_pay, list) else [])
    for item in items:
        if not isinstance(item, dict):
            continue
        explicit = _as_str(item.get("label")) or _as_str(item.get("formatted"))
        if explicit:
            return explicit
        smin = next((item.get(k) for k in ("rangeStart", "min", "minAmount") if item.get(k) is not None), None)
        smax = next((item.get(k) for k in ("rangeEnd", "max", "maxAmount") if item.get(k) is not None), None)
        formatted = _format_salary(
            smin,
            smax,
            item.get("currency"),
            item.get("frequency") or item.get("interval") or item.get("period"),
        )
        if formatted:
            return formatted
    return _as_str(j.get("salary")) or None


def parse_rippling(slug: str, company: str, body: Any) -> list[Job]:
    """Parse Rippling's public ATS board list or job payload."""
    out: list[Job] = []
    if isinstance(body, list):
        items = body
    elif isinstance(body, dict):
        items = body.get("jobs") or []
    else:
        return out
    if not isinstance(items, list):
        return out
    slug_str = _as_str(slug)
    for j in items:
        if not isinstance(j, dict):
            continue
        if j.get("unlistedFromSearch") is True:
            continue
        jid = j.get("uuid") if j.get("uuid") is not None else j.get("id")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()
        comp_name = _as_str(company) or _as_str(j.get("companyName")) or slug_str
        default_url = f"https://ats.rippling.com/{slug_str}/jobs/{jid_str}" if slug_str else ""
        url = _as_str(j.get("url")) or _as_str(j.get("applyUrl")) or default_url
        out.append(Job(
            job_id=f"rippling:{slug_str}:{jid_str}",
            ats="rippling",
            company=comp_name,
            title=_as_str(j.get("name")) or _as_str(j.get("title")),
            location=_rippling_location(j),
            url=url,
            description=_rippling_description(j),
            posted_at=_normalize_posted_at(
                j.get("createdOn") or j.get("publishedAt") or j.get("updatedOn")
            ),
            salary=_rippling_salary(j),
            employment_type=_rippling_employment_type(j),
        ))
    return out


# --------------------------------------------------------------------------
# Public feed parsers (Remotive, Himalayas, Arbeitnow).
# --------------------------------------------------------------------------

def parse_remotive(body: Any) -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("jobs") or []
    if not isinstance(items, list):
        return out
    for j in items:
        if not isinstance(j, dict):
            continue
        jid = j.get("id")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()
        raw_loc = _as_str(j.get("candidate_required_location"))
        location = _normalize_remote_location(raw_loc, is_remote=not raw_loc)
        out.append(Job(
            job_id=f"remotive:{jid_str}",
            ats="remotive",
            company=_as_str(j.get("company_name")),
            title=_as_str(j.get("title")),
            location=location,
            url=_as_str(j.get("url")),
            description=strip_html(j.get("description")),
            posted_at=_normalize_posted_at(j.get("publication_date")),
            salary=_as_str(j.get("salary")) or None,
        ))
    return out


def parse_himalayas(body: Any) -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("jobs") or []
    if not isinstance(items, list):
        return out
    for j in items:
        if not isinstance(j, dict):
            continue
        jid = j.get("id")
        if jid is None or str(jid).strip() == "":
            jid = j.get("slug") or j.get("guid")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()

        restrictions = j.get("locationRestrictions")
        loc_parts: list[str] = []
        if isinstance(restrictions, list):
            for item in restrictions:
                if isinstance(item, str) and item.strip():
                    val = "India" if item.strip().upper() == "IN" else item.strip()
                    if val not in loc_parts:
                        loc_parts.append(val)
                elif isinstance(item, dict):
                    name = (
                        _as_str(item.get("name"))
                        or _as_str(item.get("alpha2"))
                        or _as_str(item.get("code"))
                    )
                    if name.upper() == "IN":
                        name = "India"
                    if name and name not in loc_parts:
                        loc_parts.append(name)
        location = _normalize_remote_location(", ".join(loc_parts), is_remote=True) if loc_parts else "Remote"

        tz_parts: list[str] = []
        tz_raw = j.get("timezoneRestrictions")
        if isinstance(tz_raw, list):
            for item in tz_raw:
                if isinstance(item, (int, float)) and not isinstance(item, bool):
                    tz_parts.append(f"UTC{item:+g}")
                elif isinstance(item, str) and item.strip():
                    tz_parts.append(item.strip())
                elif isinstance(item, dict):
                    tz = (
                        _as_str(item.get("timezone"))
                        or _as_str(item.get("name"))
                        or _as_str(item.get("code"))
                    )
                    if tz:
                        tz_parts.append(tz)

        url = _as_str(j.get("applicationLink")) or _as_str(j.get("guid")) or _as_str(j.get("url"))
        description = strip_html(j.get("description")) or _as_str(j.get("excerpt"))
        salary = _format_salary(
            j.get("minSalary"),
            j.get("maxSalary"),
            j.get("currency") or j.get("salaryCurrency"),
            j.get("salaryPeriod") or j.get("salary_period") or "YEAR",
        )

        out.append(Job(
            job_id=f"himalayas:{jid_str}",
            ats="himalayas",
            company=_as_str(j.get("companyName")),
            title=_as_str(j.get("title")),
            location=location,
            url=url,
            description=description,
            posted_at=_normalize_posted_at(j.get("pubDate")),
            salary=salary,
            employment_type=_as_str(j.get("employmentType")) or None,
            location_restrictions=tuple(loc_parts),
            timezone_restrictions=tuple(tz_parts),
        ))
    return out


def parse_arbeitnow(body: Any) -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("data") or []
    if not isinstance(items, list):
        return out
    for j in items:
        if not isinstance(j, dict):
            continue
        jid = j.get("slug")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()
        location = _normalize_remote_location(_as_str(j.get("location")), is_remote=bool(j.get("remote")))
        out.append(Job(
            job_id=f"arbeitnow:{jid_str}",
            ats="arbeitnow",
            company=_as_str(j.get("company_name")) or _as_str(j.get("company")),
            title=_as_str(j.get("title")),
            location=location,
            url=_as_str(j.get("url")),
            description=strip_html(j.get("description")),
            posted_at=_normalize_posted_at(j.get("created_at")),
            salary=_as_str(j.get("salary")) or None,
        ))
    return out


ENDPOINTS = {
    "greenhouse":      ("https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", parse_greenhouse),
    "lever":           ("https://api.lever.co/v0/postings/{slug}?mode=json", parse_lever),
    "ashby":           ("https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true", parse_ashby),
    "workable":        ("https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true", parse_workable),
    "smartrecruiters": ("https://api.smartrecruiters.com/v1/companies/{slug}/postings", parse_smartrecruiters),
    "recruitee":       ("https://{slug}.recruitee.com/api/offers/", parse_recruitee),
    "rippling":        ("https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs", parse_rippling),
}


def enabled_ats(sources: Any) -> set[str]:
    if not isinstance(sources, dict):
        return set()
    allowed: set[str] = set()
    if bool(sources.get("use_companies_file", True)):
        allowed.update({"greenhouse", "lever", "ashby"})
    extra_cfg = sources.get("extra_ats")
    if isinstance(extra_cfg, dict):
        allowed.update(
            ats for ats in ("workable", "smartrecruiters", "recruitee", "rippling")
            if extra_cfg.get(ats)
        )
    return allowed & set(ENDPOINTS)


def _valid_response_envelope(source: str, body: Any) -> bool:
    if source in {"lever", "rippling"} and isinstance(body, list):
        return True
    if source == "workable" and isinstance(body, dict):
        return isinstance(body.get("results"), list) or isinstance(body.get("jobs"), list)
    field_by_source = {
        "greenhouse": "jobs",
        "lever": "data",
        "ashby": "jobs",
        "workable": "results",
        "smartrecruiters": "content",
        "recruitee": "offers",
        "remotive": "jobs",
        "himalayas": "jobs",
        "arbeitnow": "data",
    }
    field_name = field_by_source.get(source.lower())
    return (
        isinstance(body, dict)
        and field_name is not None
        and isinstance(body.get(field_name), list)
    )


def _hydrate_smartrecruiters_detail(
    slug: str,
    jid: str,
    job: Job,
    sess: Any,
    warnings: list[str] | None,
) -> None:
    """Populate description, salary, and apply URL from SmartRecruiters' detail endpoint."""
    try:
        detail_url = (
            f"https://api.smartrecruiters.com/v1/companies/"
            f"{quote(slug, safe='')}/postings/{quote(jid, safe='')}"
        )
        dr = sess.get(
            detail_url, headers=UA, timeout=TIMEOUT,
            allow_redirects=False,
        )
        try:
            if dr.status_code == 200:
                detail = dr.json()
                if isinstance(detail, dict):
                    job.description = _smartrecruiters_description(detail) or job.description
                    if not job.salary:
                        job.salary = _as_str(detail.get("salary")) or None
                    job.url = (
                        _as_str(detail.get("applyUrl"))
                        or _as_str(detail.get("postingUrl"))
                        or job.url
                    )
            else:
                _warn(
                    f"smartrecruiters/{slug}/{jid} details -> HTTP {dr.status_code}",
                    warnings,
                )
        finally:
            dr.close()
    except Exception as e:
        _warn(f"smartrecruiters/{slug}/{jid} details -> {type(e).__name__}", warnings)


def _hydrate_rippling_detail(
    slug: str,
    jid: str,
    job: Job,
    sess: Any,
    warnings: list[str] | None,
) -> None:
    """Populate description, date, locations, pay, and URL from Rippling's detail endpoint."""
    try:
        detail_url = (
            f"https://api.rippling.com/platform/api/ats/v1/board/"
            f"{quote(slug, safe='')}/jobs/{quote(jid, safe='')}"
        )
        dr = sess.get(
            detail_url, headers=UA, timeout=TIMEOUT,
            allow_redirects=False,
        )
        try:
            if dr.status_code == 200:
                detail = dr.json()
                if isinstance(detail, dict):
                    job.description = _rippling_description(detail) or job.description
                    if not job.posted_at:
                        job.posted_at = _normalize_posted_at(
                            detail.get("createdOn") or detail.get("publishedAt") or detail.get("updatedOn")
                        )
                    if not job.salary:
                        job.salary = _rippling_salary(detail)
                    if not job.employment_type:
                        job.employment_type = _rippling_employment_type(detail)
                    detail_loc = _rippling_location(detail)
                    if detail_loc and (not job.location or len(detail_loc) > len(job.location)):
                        job.location = detail_loc
                    job.url = (
                        _as_str(detail.get("url"))
                        or _as_str(detail.get("applyUrl"))
                        or job.url
                    )
            else:
                _warn(
                    f"rippling/{slug}/{jid} details -> HTTP {dr.status_code}",
                    warnings,
                )
        finally:
            dr.close()
    except Exception as e:
        _warn(f"rippling/{slug}/{jid} details -> {type(e).__name__}", warnings)


def hydrate_missing_descriptions(
    jobs: Iterable[Job],
    session: requests.Session | None = None,
    warnings: list[str] | None = None,
) -> None:
    """Fetch full details for surviving SmartRecruiters or Rippling jobs beyond max_details."""
    hydrators = {
        "smartrecruiters": _hydrate_smartrecruiters_detail,
        "rippling": _hydrate_rippling_detail,
    }
    pending = [
        j for j in jobs
        if j.ats in hydrators and not (j.description and j.description.strip())
    ]
    if not pending:
        return
    own_session = session is None
    sess = session or requests.Session()
    try:
        for job in pending:
            parts = job.job_id.split(":", 2)
            if len(parts) != 3 or not parts[1] or not parts[2]:
                continue
            hydrators[job.ats](parts[1], parts[2], job, sess, warnings)
    finally:
        if own_session:
            sess.close()


def _parse_json_response(
    r: Any,
    label: str,
    warnings: list[str] | None,
) -> tuple[bool, Any]:
    """Decode a JSON response or record a clear non-JSON warning."""
    try:
        return True, r.json()
    except ValueError:
        _warn(f"{label} -> non-JSON response (HTTP {r.status_code})", warnings)
        return False, None


def _fetch_rippling_board(
    slug: str,
    company: str | None,
    sess: Any,
    warnings: list[str] | None,
    max_details: int = 50,
) -> list[Job]:
    """Fetch Rippling board list and hydrate job details up to max_details."""
    url = ENDPOINTS["rippling"][0].format(slug=quote(slug, safe=""))
    comp_name = company or slug
    try:
        r = _get_ats_board_with_retry(sess, url, f"rippling/{slug}")
        try:
            if r.status_code != 200:
                _warn(f"rippling/{slug} -> HTTP {r.status_code}", warnings)
                return []
            ok, body = _parse_json_response(r, f"rippling/{slug}", warnings)
            if not ok:
                return []
            if not _valid_response_envelope("rippling", body):
                _warn(f"rippling/{slug} -> invalid response envelope", warnings)
                return []
            jobs = parse_rippling(slug, comp_name, body)
        finally:
            r.close()
    except Exception as e:
        _warn(f"rippling/{slug} -> {type(e).__name__}", warnings)
        return []

    details_fetched = 0
    attempted_detail_ids: set[str] = set()
    for job in jobs:
        if job.description:
            continue
        jid = job.job_id.rsplit(":", 1)[-1]
        if not jid or jid in attempted_detail_ids or details_fetched >= max_details:
            continue
        attempted_detail_ids.add(jid)
        details_fetched += 1
        _hydrate_rippling_detail(slug, jid, job, sess, warnings)

    return jobs


def _fetch_smartrecruiters_board(
    slug: str,
    company: str | None,
    sess: Any,
    warnings: list[str] | None,
    max_pages: int = 5,
    max_details: int = 50,
) -> list[Job]:
    """Fetch SmartRecruiters pages and hydrate summary records with details."""
    base = ENDPOINTS["smartrecruiters"][0].format(slug=slug)
    comp_name = company or slug
    jobs: list[Job] = []
    seen_ids: set[str] = set()
    offset = 0
    limit = 100
    details_fetched = 0
    attempted_detail_ids: set[str] = set()

    for page in range(max_pages):
        try:
            if page == 0:
                r = sess.get(base, headers=UA, timeout=TIMEOUT)
            else:
                r = sess.get(base, params={"offset": offset, "limit": limit},
                             headers=UA, timeout=TIMEOUT)
            try:
                if r.status_code != 200:
                    _warn(f"smartrecruiters/{slug} -> HTTP {r.status_code}", warnings)
                    break
                ok, body = _parse_json_response(r, f"smartrecruiters/{slug}", warnings)
                if not ok:
                    break
            finally:
                r.close()
        except Exception as e:
            _warn(f"smartrecruiters/{slug} -> {type(e).__name__}", warnings)
            break

        items = body.get("content") if isinstance(body, dict) else None
        if not isinstance(items, list):
            _warn(f"smartrecruiters/{slug} -> invalid response envelope", warnings)
            break
        page_jobs = parse_smartrecruiters(slug, comp_name, body)
        ref_by_id: dict[str, str] = {}
        for item in items:
            if isinstance(item, dict):
                ref = _as_str(item.get("ref"))
                if ref:
                    ref_by_id[str(item.get("id"))] = ref

        # List records may only carry a ref; hydrate the ones that would
        # otherwise reach screening with an empty description.
        for job in page_jobs:
            if job.description:
                continue
            jid = job.job_id.rsplit(":", 1)[-1]
            if jid in attempted_detail_ids:
                continue
            if details_fetched >= max_details:
                continue
            ref = ref_by_id.get(jid)
            if not ref:
                continue
            attempted_detail_ids.add(jid)
            details_fetched += 1
            _hydrate_smartrecruiters_detail(slug, jid, job, sess, warnings)

        for job in page_jobs:
            if job.job_id not in seen_ids:
                seen_ids.add(job.job_id)
                jobs.append(job)

        try:
            total = int(body.get("totalFound")) if isinstance(body, dict) else None
        except (TypeError, ValueError):
            total = None
        raw_count = len(items)
        if total is None or raw_count == 0 or offset + raw_count >= total:
            break
        offset += raw_count

    return jobs


def fetch_board(ats: str, slug: str, company: str | None = None,
                session: requests.Session | None = None,
                warnings: list[str] | None = None) -> list[Job]:
    """Hit one company's public board. Returns [] on any failure (never raises)."""
    if ats not in ENDPOINTS:
        raise ValueError(f"unknown ATS: {ats}")
    url_tpl, parser = ENDPOINTS[ats]
    sess = session or requests
    if ats == "smartrecruiters":
        return _fetch_smartrecruiters_board(slug, company, sess, warnings)
    if ats == "rippling":
        return _fetch_rippling_board(slug, company, sess, warnings)
    try:
        r = _get_ats_board_with_retry(
            sess, url_tpl.format(slug=slug), f"{ats}/{slug}",
        )
        try:
            if r.status_code != 200:
                _warn(f"{ats}/{slug} -> HTTP {r.status_code}", warnings)
                return []
            ok, body = _parse_json_response(r, f"{ats}/{slug}", warnings)
            if not ok:
                return []
            if not _valid_response_envelope(ats, body):
                _warn(f"{ats}/{slug} -> invalid response envelope", warnings)
                return []
            return parser(slug, company or slug, body)
        finally:
            r.close()
    except Exception as e:  # dead slug, rate limit, network blip
        _warn(f"{ats}/{slug} -> {type(e).__name__}", warnings)
        return []


def _fetch_public_feed(
    name: str,
    url: str,
    parser: Any,
    session: requests.Session | None = None,
    warnings: list[str] | None = None,
) -> list[Job]:
    sess = session or requests
    try:
        r = sess.get(url, headers=UA, timeout=TIMEOUT)
        try:
            if r.status_code != 200:
                _warn(f"{name} -> HTTP {r.status_code}", warnings)
                return []
            body = r.json()
            if not _valid_response_envelope(name.lower(), body):
                _warn(f"{name} -> invalid response envelope", warnings)
                return []
            return parser(body)
        finally:
            r.close()
    except Exception as e:
        _warn(f"{name} -> {type(e).__name__}", warnings)
        return []


def fetch_remotive(
    session: requests.Session | None = None,
    *,
    warnings: list[str] | None = None,
) -> list[Job]:
    """Fetch from Remotive public API. No key needed."""
    return _fetch_public_feed(
        "Remotive",
        "https://remotive.com/api/remote-jobs",
        parse_remotive,
        session=session,
        warnings=warnings,
    )


def fetch_himalayas(
    session: requests.Session | None = None,
    *,
    warnings: list[str] | None = None,
    max_pages: int = 5,
) -> list[Job]:
    """Fetch from Himalayas public API, following its bounded cursor.

    The browse endpoint caps each response well below the requested limit, so
    one request is not enough to see the whole feed.
    """
    sess = session or requests
    url = "https://himalayas.app/jobs/api?limit=100"
    jobs: list[Job] = []
    seen_cursors: set[str] = set()
    for _ in range(max_pages):
        try:
            r = sess.get(url, headers=UA, timeout=TIMEOUT)
            try:
                if r.status_code != 200:
                    _warn(f"Himalayas -> HTTP {r.status_code}", warnings)
                    break
                body = r.json()
                if not _valid_response_envelope("himalayas", body):
                    _warn("Himalayas -> invalid response envelope", warnings)
                    break
                jobs.extend(parse_himalayas(body))
                cursor = (
                    body.get("nextCursor") or body.get("next_cursor")
                    if isinstance(body, dict) else None
                )
                if not cursor:
                    break
                cursor_str = str(cursor)
                if cursor_str in seen_cursors:
                    break
                seen_cursors.add(cursor_str)
                url = f"https://himalayas.app/jobs/api?limit=100&cursor={quote(cursor_str)}"
            finally:
                r.close()
        except Exception as e:
            _warn(f"Himalayas -> {type(e).__name__}", warnings)
            break
    return jobs


def fetch_arbeitnow(
    session: requests.Session | None = None,
    *,
    warnings: list[str] | None = None,
    max_pages: int = 5,
) -> list[Job]:
    """Fetch from Arbeitnow public API. No key needed."""
    sess = session or requests
    endpoint = "https://www.arbeitnow.com/api/job-board-api"
    jobs: list[Job] = []
    for page in range(1, max_pages + 1):
        url = endpoint if page == 1 else f"{endpoint}?page={page}"
        try:
            r = sess.get(url, headers=UA, timeout=TIMEOUT)
            try:
                if r.status_code != 200:
                    _warn(f"Arbeitnow page {page} -> HTTP {r.status_code}", warnings)
                    break
                body = r.json()
                if not _valid_response_envelope("arbeitnow", body):
                    _warn(f"Arbeitnow page {page} -> invalid response envelope", warnings)
                    break
                jobs.extend(parse_arbeitnow(body))
                links = body.get("links") if isinstance(body, dict) else None
                meta = body.get("meta") if isinstance(body, dict) else None
                next_link = links.get("next") if isinstance(links, dict) else None
                try:
                    last_page = int(meta.get("last_page")) if isinstance(meta, dict) else page
                except (TypeError, ValueError):
                    last_page = page
                if not next_link and page >= last_page:
                    break
            finally:
                r.close()
        except Exception as e:
            _warn(f"Arbeitnow page {page} -> {type(e).__name__}", warnings)
            break
    return jobs


def _job_quality_key(job: Job) -> tuple[bool, int, bool, bool, bool, str]:
    description = job.description.strip() if isinstance(job.description, str) else ""
    return (
        not bool(description),
        -len(description),
        not bool(job.salary),
        not bool(job.url),
        not bool(job.posted_at),
        job.job_id,
    )


def fetch_all(companies: Iterable[dict], sleep: float = 0.0, max_workers: int = 10,
              warnings: list[str] | None = None) -> list[Job]:
    comp_list: list[dict] = []
    for c in companies:
        if not isinstance(c, dict):
            continue
        ats = c.get("ats")
        slug = c.get("slug")
        if not isinstance(ats, str) or not ats or not isinstance(slug, str) or not slug.strip():
            continue
        if ats not in ENDPOINTS:
            _warn(f"skipping {c.get('name') or slug}: unknown ATS {ats!r}", warnings)
            continue
        name = c.get("name")
        comp_list.append({
            **c,
            "slug": slug.strip(),
            "name": name.strip() if isinstance(name, str) and name.strip() else slug.strip(),
        })
    if not comp_list:
        return []

    jobs: list[Job] = []
    # A positive sleep is a request-pacing contract; the concurrent branch
    # cannot honor it, so route it through the sequential branch.
    if max_workers <= 1 or sleep > 0:
        with requests.Session() as session:
            for c in comp_list:
                got = fetch_board(c["ats"], c["slug"], c.get("name"),
                                  session=session, warnings=warnings)
                if got:
                    print(f"  {c.get('name') or c['slug']:<28} {len(got):>4} jobs  ({c['ats']})")
                jobs.extend(got)
                if sleep > 0:
                    time.sleep(sleep)
        return sorted(jobs, key=_job_quality_key)

    def _fetch_one(c: dict) -> tuple[dict, list[Job]]:
        try:
            got = fetch_board(c["ats"], c["slug"], c.get("name"), warnings=warnings)
        except Exception as e:
            _warn(f"{c['ats']}/{c['slug']} -> {type(e).__name__}", warnings)
            got = []
        return c, got

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_fetch_one, c) for c in comp_list]
        for f in concurrent.futures.as_completed(futures):
            c, got = f.result()
            if got:
                print(f"  {c.get('name') or c['slug']:<28} {len(got):>4} jobs  ({c['ats']})")
            jobs.extend(got)

    return sorted(jobs, key=_job_quality_key)


def fetch_configured(cfg: dict, companies: list[dict]) -> tuple[list[Job], dict[str, Any]]:
    """Fetch from all configured sources. Returns (jobs, source_counts)."""
    cfg_dict = cfg if isinstance(cfg, dict) else {}
    comp_list = []
    for company in companies or []:
        if not isinstance(company, dict):
            continue
        slug = company.get("slug")
        ats = company.get("ats")
        if not isinstance(slug, str) or not slug.strip() or not isinstance(ats, str):
            continue
        name = company.get("name")
        comp_list.append({
            **company,
            "slug": slug.strip(),
            "name": name.strip() if isinstance(name, str) and name.strip() else slug.strip(),
        })
    sources = cfg_dict.get("sources") or {}
    if not isinstance(sources, dict):
        sources = {}

    all_jobs: list[Job] = []
    warnings: list[str] = []
    source_counts: dict[str, Any] = {}

    allowed_ats = enabled_ats(sources)

    if allowed_ats:
        filtered_companies = [
            c for c in comp_list
            if isinstance(c, dict) and isinstance(c.get("ats"), str)
            and c.get("ats") in allowed_ats and c.get("slug")
        ]
        try:
            ats_jobs = fetch_all(filtered_companies, warnings=warnings)
        except Exception as e:
            _warn(f"ATS boards -> {type(e).__name__}", warnings)
            ats_jobs = []
        all_jobs.extend(ats_jobs)
        source_counts["ats_boards"] = len(ats_jobs)
        source_counts["ats_health"] = summarize_ats_health(
            filtered_companies, warnings, ats_jobs,
        )

    feeds_cfg = sources.get("feeds") or {}
    if not isinstance(feeds_cfg, dict):
        feeds_cfg = {}

    with requests.Session() as session:
        for feed_name, feed_fn in (
            ("remotive", fetch_remotive),
            ("himalayas", fetch_himalayas),
            ("arbeitnow", fetch_arbeitnow),
        ):
            if feeds_cfg.get(feed_name):
                try:
                    got = feed_fn(session, warnings=warnings)
                except Exception as e:
                    _warn(f"{feed_name} -> {type(e).__name__}", warnings)
                    got = []
                all_jobs.extend(got)
                source_counts[feed_name] = len(got)

    source_counts["warnings"] = warnings
    return all_jobs, source_counts


_BOARD_WARNING_RE = re.compile(r"^([a-z0-9_-]+)/([^/\s]+)\s*->", re.IGNORECASE)


def summarize_ats_health(
    companies: Iterable[dict],
    warnings: Iterable[str],
    jobs: Iterable[Job],
) -> dict[str, Any]:
    """Summarize per-ATS board success/failure counts without altering fetch_all's signature."""
    by_ats: dict[str, dict[str, int]] = {}
    configured_keys: set[tuple[str, str]] = set()
    for c in companies:
        if not isinstance(c, dict):
            continue
        ats = c.get("ats")
        slug = c.get("slug")
        if not isinstance(ats, str) or not isinstance(slug, str) or not slug.strip():
            continue
        ats_key = ats.strip().lower()
        slug_key = slug.strip().lower()
        configured_keys.add((ats_key, slug_key))
        bucket = by_ats.setdefault(ats_key, {"configured": 0, "succeeded": 0, "failed": 0, "jobs": 0})
        bucket["configured"] += 1

    failed_keys: set[tuple[str, str]] = set()
    for w in warnings or []:
        if not isinstance(w, str):
            continue
        m = _BOARD_WARNING_RE.match(w.strip())
        if not m:
            continue
        key = (m.group(1).lower(), m.group(2).lower())
        if not configured_keys or key in configured_keys:
            failed_keys.add(key)

    for ats_key, _ in failed_keys:
        if ats_key in by_ats:
            by_ats[ats_key]["failed"] += 1

    for j in jobs or []:
        if isinstance(j, Job):
            ats_key = j.ats.strip().lower()
            if ats_key in by_ats:
                by_ats[ats_key]["jobs"] += 1

    total_cfg = 0
    total_fail = 0
    for bucket in by_ats.values():
        bucket["failed"] = min(bucket["failed"], bucket["configured"])
        bucket["succeeded"] = max(0, bucket["configured"] - bucket["failed"])
        total_cfg += bucket["configured"]
        total_fail += bucket["failed"]

    return {
        "configured": total_cfg,
        "succeeded": max(0, total_cfg - total_fail),
        "failed": total_fail,
        "by_ats": by_ats,
    }


def _candidate_slugs(slug: str) -> list[str]:
    base = slug.strip()
    variants = [base]
    if base.endswith("-careers") and len(base) > 8:
        variants.append(base[:-8])
    elif not base.endswith("-careers"):
        variants.append(f"{base}-careers")
    return list(dict.fromkeys(v for v in variants if v))


def probe_company_boards(
    companies: Iterable[dict],
    *,
    session: requests.Session | None = None,
    discover: bool = True,
    max_workers: int = 8,
) -> list[dict[str, Any]]:
    """Audit configured boards and optionally probe other ATS endpoints for broken/empty boards."""
    comp_list = [
        {
            "ats": str(c.get("ats") or "").strip().lower(),
            "slug": str(c.get("slug") or "").strip(),
            "name": str(c.get("name") or c.get("slug") or "").strip(),
        }
        for c in (companies or [])
        if isinstance(c, dict) and isinstance(c.get("ats"), str) and isinstance(c.get("slug"), str)
    ]
    if not comp_list:
        return []

    def _probe_one(entry: dict[str, str]) -> dict[str, Any]:
        ats = entry["ats"]
        slug = entry["slug"]
        name = entry["name"]
        board_warnings: list[str] = []
        if ats not in ENDPOINTS:
            return {**entry, "jobs": 0, "warnings": [f"unknown ATS: {ats}"], "suggestions": []}
        got = fetch_board(ats, slug, name, session=session, warnings=board_warnings)
        suggestions: list[dict[str, Any]] = []
        if discover and (board_warnings or not got):
            cand_slugs = _candidate_slugs(slug)
            for alt_ats in ENDPOINTS:
                for cand_slug in cand_slugs:
                    if alt_ats == ats and cand_slug == slug:
                        continue
                    alt_warnings: list[str] = []
                    alt_jobs = fetch_board(
                        alt_ats, cand_slug, name, session=session, warnings=alt_warnings,
                    )
                    if alt_jobs and not alt_warnings:
                        suggestions.append({
                            "ats": alt_ats,
                            "slug": cand_slug,
                            "jobs": len(alt_jobs),
                        })
                        break
        return {
            **entry,
            "jobs": len(got),
            "warnings": board_warnings,
            "suggestions": suggestions,
        }

    if session is not None or max_workers <= 1:
        return [_probe_one(c) for c in comp_list]

    results: list[dict[str, Any] | None] = [None] * len(comp_list)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(_probe_one, c): idx for idx, c in enumerate(comp_list)}
        for fut in concurrent.futures.as_completed(future_map):
            results[future_map[fut]] = fut.result()
    return [r for r in results if r is not None]
