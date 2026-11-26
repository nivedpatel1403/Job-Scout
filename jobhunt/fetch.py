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

import requests

UA = {"User-Agent": "jobhunt/1.0 (personal job search agent)"}
TIMEOUT = 20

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
            posted_at=j.get("updated_at") or j.get("first_published"),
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
        posted = None
        if isinstance(ts, (int, float)):
            posted = time.strftime("%Y-%m-%d", time.gmtime(ts / 1000))
        out.append(Job(
            job_id=f"lever:{slug}:{j.get('id')}",
            ats="lever",
            company=company,
            title=(j.get("text") or "").strip(),
            location=(cats.get("location") or "").strip(),
            url=j.get("hostedUrl") or j.get("applyUrl") or "",
            description="\n\n".join(c for c in chunks if c).strip(),
            posted_at=posted,
            salary=cats.get("commitment"),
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
        out.append(Job(
            job_id=f"ashby:{slug}:{j.get('id')}",
            ats="ashby",
            company=company,
            title=(j.get("title") or "").strip(),
            location=(j.get("location") or "").strip(),
            url=j.get("jobUrl") or j.get("applyUrl") or "",
            description=(j.get("descriptionPlain") or strip_html(j.get("descriptionHtml")) or "").strip(),
            posted_at=j.get("publishedAt"),
            salary=salary,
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
        return datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m-%d")
    except (OSError, OverflowError, ValueError):
        return None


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
        n = int(m.group(1))
        unit = m.group(2)
    else:
        m2 = _REL_ARTICLE_RE.search(low)
        if not m2:
            return None
        n = 1
        unit = m2.group(1)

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
    else:
        unit = ""

    if lo is not None and hi is not None and int(lo) != int(hi):
        if lo > hi:
            lo, hi = hi, lo
        return f"{sym}{int(lo):,} - {sym}{int(hi):,}{unit}"
    val = lo if lo is not None else hi
    return f"{sym}{int(val):,}{unit}"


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


def _api_cfg(cfg: Any, name: str) -> dict[str, Any]:
    if not isinstance(cfg, dict):
        return {}
    if "sources" in cfg:
        sources = cfg.get("sources") or {}
        if not isinstance(sources, dict):
            return {}
        apis = sources.get("search_apis") or {}
        if not isinstance(apis, dict):
            return {}
        sub = apis.get(name) or {}
        return sub if isinstance(sub, dict) else {}
    return cfg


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
# Extra ATS parsers (Workable, SmartRecruiters, Recruitee).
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

        out.append(Job(
            job_id=f"smartrecruiters:{slug_str}:{jid_str}",
            ats="smartrecruiters",
            company=comp_name,
            title=_as_str(j.get("name")) or _as_str(j.get("title")),
            location=location,
            url=url,
            description="\n\n".join(desc_chunks).strip(),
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

        url = _as_str(j.get("applicationLink")) or _as_str(j.get("guid")) or _as_str(j.get("url"))
        description = strip_html(j.get("description")) or _as_str(j.get("excerpt"))
        salary = _format_salary(
            j.get("minSalary"),
            j.get("maxSalary"),
            j.get("salaryCurrency"),
            "YEAR",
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


# --------------------------------------------------------------------------
# Aggregator parsers (Adzuna, JSearch, SerpAPI Google Jobs).
# --------------------------------------------------------------------------

def parse_adzuna(body: Any, country: str = "in") -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("results") or []
    if not isinstance(items, list):
        return out
    c_code = _as_str(country).lower() or "in"
    cur_map = {"in": "INR", "us": "USD", "gb": "GBP", "uk": "GBP"}
    currency = cur_map.get(c_code, "INR")

    for j in items:
        if not isinstance(j, dict):
            continue
        jid = j.get("id")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()

        comp_obj = j.get("company")
        company = _as_str(comp_obj.get("display_name")) if isinstance(comp_obj, dict) else _as_str(comp_obj)

        loc_obj = j.get("location")
        location = ""
        if isinstance(loc_obj, dict):
            location = _as_str(loc_obj.get("display_name"))
            if not location and isinstance(loc_obj.get("area"), list):
                location = ", ".join(_as_str(a) for a in loc_obj["area"] if _as_str(a))
        elif isinstance(loc_obj, str):
            location = loc_obj.strip()

        predicted_raw = j.get("salary_is_predicted")
        if isinstance(predicted_raw, bool):
            is_predicted = predicted_raw
        elif isinstance(predicted_raw, (int, float)):
            is_predicted = predicted_raw != 0
        elif isinstance(predicted_raw, str):
            is_predicted = predicted_raw.strip().lower() in ("1", "true", "yes")
        else:
            is_predicted = False

        salary = None if is_predicted else _format_salary(
            j.get("salary_min"),
            j.get("salary_max"),
            currency,
            "YEAR",
        )

        out.append(Job(
            job_id=f"adzuna:{c_code}:{jid_str}",
            ats="adzuna",
            company=company,
            title=strip_html(j.get("title")) or _as_str(j.get("title")),
            location=location,
            url=_as_str(j.get("redirect_url")) or _as_str(j.get("url")),
            description=strip_html(j.get("description")),
            posted_at=_normalize_posted_at(j.get("created")),
            salary=salary,
        ))
    return out


def parse_jsearch(body: Any) -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("data") or []
    if not isinstance(items, list):
        return out
    for j in items:
        if not isinstance(j, dict):
            continue
        jid = j.get("job_id")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()

        city = _as_str(j.get("job_city"))
        state = _as_str(j.get("job_state"))
        country_raw = _as_str(j.get("job_country"))
        country_norm = "India" if country_raw.upper() == "IN" else country_raw
        loc_parts: list[str] = []
        for p in (city, state, country_norm):
            if p and p not in loc_parts:
                loc_parts.append(p)
        location = _normalize_remote_location(", ".join(loc_parts), is_remote=bool(j.get("job_is_remote")))

        posted_at = (
            _normalize_posted_at(j.get("job_posted_at_datetime_utc"))
            or _normalize_posted_at(j.get("job_posted_at_timestamp"))
        )
        salary = _format_salary(
            j.get("job_min_salary"),
            j.get("job_max_salary"),
            j.get("job_salary_currency"),
            j.get("job_salary_period"),
        )

        out.append(Job(
            job_id=f"jsearch:{jid_str}",
            ats="jsearch",
            company=_as_str(j.get("employer_name")),
            title=_as_str(j.get("job_title")),
            location=location,
            url=_as_str(j.get("job_apply_link")) or _as_str(j.get("job_google_link")),
            description=strip_html(j.get("job_description")),
            posted_at=posted_at,
            salary=salary,
        ))
    return out


def parse_serpapi(body: Any) -> list[Job]:
    out: list[Job] = []
    if not isinstance(body, dict):
        return out
    items = body.get("jobs_results") or []
    if not isinstance(items, list):
        return out
    for j in items:
        if not isinstance(j, dict):
            continue
        jid = j.get("job_id")
        if jid is None or str(jid).strip() == "":
            continue
        jid_str = str(jid).strip()

        ext = j.get("detected_extensions")
        if not isinstance(ext, dict):
            ext = {}

        location = _normalize_remote_location(
            _as_str(j.get("location")),
            is_remote=bool(ext.get("work_from_home")),
        )

        url = ""
        apply_opts = j.get("apply_options")
        if isinstance(apply_opts, list):
            for opt in apply_opts:
                if isinstance(opt, dict):
                    link = _as_str(opt.get("link"))
                    if link:
                        url = link
                        break
        if not url:
            url = _as_str(j.get("share_link"))
        if not url:
            rel_links = j.get("related_links")
            if isinstance(rel_links, list):
                for rl in rel_links:
                    if isinstance(rl, dict):
                        link = _as_str(rl.get("link"))
                        if link:
                            url = link
                            break

        out.append(Job(
            job_id=f"serpapi:{jid_str}",
            ats="serpapi",
            company=_as_str(j.get("company_name")),
            title=_as_str(j.get("title")),
            location=location,
            url=url,
            description=strip_html(j.get("description")),
            posted_at=_parse_relative_date(ext.get("posted_at")),
            salary=_as_str(ext.get("salary")) or None,
        ))
    return out


ENDPOINTS = {
    "greenhouse":      ("https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", parse_greenhouse),
    "lever":           ("https://api.lever.co/v0/postings/{slug}?mode=json", parse_lever),
    "ashby":           ("https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true", parse_ashby),
    "workable":        ("https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true", parse_workable),
    "smartrecruiters": ("https://api.smartrecruiters.com/v1/companies/{slug}/postings", parse_smartrecruiters),
    "recruitee":       ("https://{slug}.recruitee.com/api/offers/", parse_recruitee),
}


def fetch_board(ats: str, slug: str, company: str | None = None,
                session: requests.Session | None = None) -> list[Job]:
    """Hit one company's public board. Returns [] on any failure (never raises)."""
    if ats not in ENDPOINTS:
        raise ValueError(f"unknown ATS: {ats}")
    url_tpl, parser = ENDPOINTS[ats]
    sess = session or requests
    try:
        r = sess.get(url_tpl.format(slug=slug), headers=UA, timeout=TIMEOUT)
        try:
            if r.status_code != 200:
                print(f"  ! {ats}/{slug} -> HTTP {r.status_code}")
                return []
            return parser(slug, company or slug, r.json())
        finally:
            r.close()
    except Exception as e:  # dead slug, rate limit, network blip
        print(f"  ! {ats}/{slug} -> {type(e).__name__}: {e}")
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
            return parser(r.json())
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
) -> list[Job]:
    """Fetch from Himalayas public API. No key needed."""
    return _fetch_public_feed(
        "Himalayas",
        "https://himalayas.app/jobs/api?limit=100",
        parse_himalayas,
        session=session,
        warnings=warnings,
    )


def fetch_arbeitnow(
    session: requests.Session | None = None,
    *,
    warnings: list[str] | None = None,
) -> list[Job]:
    """Fetch from Arbeitnow public API. No key needed."""
    return _fetch_public_feed(
        "Arbeitnow",
        "https://www.arbeitnow.com/api/job-board-api",
        parse_arbeitnow,
        session=session,
        warnings=warnings,
    )


def fetch_adzuna(
    queries: list[str],
    cfg: dict,
    session: requests.Session | None = None,
    *,
    warnings: list[str] | None = None,
) -> list[Job]:
    """Fetch from Adzuna India API. Returns [] with warning if keys missing or quota exceeded."""
    app_id = (os.getenv("ADZUNA_APP_ID") or "").strip()
    app_key = (os.getenv("ADZUNA_APP_KEY") or "").strip()
    if not app_id or not app_key:
        _warn("ADZUNA_APP_ID / ADZUNA_APP_KEY missing, skipped", warnings)
        return []
    if not queries:
        return []

    api_cfg = _api_cfg(cfg, "adzuna")
    country = _as_str(api_cfg.get("country")).lower() or "in"
    location = _as_str(api_cfg.get("location")) or "Bangalore"
    results_per_page = _safe_pos_int(api_cfg.get("results_per_page"), 50)
    max_pages = _safe_pos_int(api_cfg.get("max_pages"), 2)
    max_queries = _safe_pos_int(api_cfg.get("max_queries_per_run"), len(queries))
    max_age = _max_age_cfg(cfg)

    sess = session or requests
    jobs: list[Job] = []
    for q in list(queries)[:max_queries]:
        if not isinstance(q, str) or not q.strip():
            continue
        q_clean = q.strip()
        for page in range(1, max_pages + 1):
            url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
            params: dict[str, Any] = {
                "app_id": app_id,
                "app_key": app_key,
                "what": q_clean,
                "where": location,
                "results_per_page": results_per_page,
            }
            if max_age is not None:
                params["max_days_old"] = max_age
            try:
                r = sess.get(url, params=params, headers=UA, timeout=TIMEOUT)
                try:
                    if r.status_code in (401, 402, 403, 429):
                        _warn(f"Adzuna HTTP {r.status_code}, skipped remaining queries", warnings)
                        return jobs
                    if r.status_code != 200:
                        _warn(f"Adzuna HTTP {r.status_code}", warnings)
                        break
                    body = r.json()
                    jobs.extend(parse_adzuna(body, country=country))
                    raw_results = body.get("results") if isinstance(body, dict) else None
                    if not isinstance(raw_results, list) or len(raw_results) < results_per_page:
                        break
                finally:
                    r.close()
            except Exception as e:
                _warn(f"Adzuna -> {type(e).__name__}", warnings)
                break
    return jobs


def fetch_jsearch(
    queries: list[str],
    cfg: dict,
    session: requests.Session | None = None,
    *,
    warnings: list[str] | None = None,
) -> list[Job]:
    """Fetch from JSearch via RapidAPI. Returns [] with warning if key missing or quota exceeded."""
    api_key = (os.getenv("JSEARCH_API_KEY") or "").strip()
    if not api_key:
        _warn("JSEARCH_API_KEY missing, skipped", warnings)
        return []
    if not queries:
        return []

    api_cfg = _api_cfg(cfg, "jsearch")
    country = _as_str(api_cfg.get("country")).upper() or "IN"
    date_posted = _as_str(api_cfg.get("date_posted"))
    if not date_posted:
        max_age = _max_age_cfg(cfg)
        if max_age is not None and max_age <= 1:
            date_posted = "today"
        elif max_age is not None and max_age <= 3:
            date_posted = "3days"
        elif max_age is not None and max_age <= 7:
            date_posted = "week"
        else:
            date_posted = "month"
    max_queries = _safe_pos_int(api_cfg.get("max_queries_per_run"), 10)
    max_pages = _safe_pos_int(api_cfg.get("max_pages"), 1)

    headers = {
        **UA,
        "X-RapidAPI-Key": api_key,
        "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
    }
    sess = session or requests
    jobs: list[Job] = []
    for q in list(queries)[:max_queries]:
        if not isinstance(q, str) or not q.strip():
            continue
        params = {
            "query": q.strip(),
            "page": "1",
            "num_pages": str(max_pages),
            "date_posted": date_posted,
            "country": country,
        }
        try:
            r = sess.get(
                "https://jsearch.p.rapidapi.com/search",
                params=params,
                headers=headers,
                timeout=TIMEOUT,
            )
            try:
                if r.status_code in (401, 402, 403, 429):
                    _warn(f"JSearch HTTP {r.status_code}, skipped remaining queries", warnings)
                    return jobs
                if r.status_code != 200:
                    _warn(f"JSearch HTTP {r.status_code}", warnings)
                    continue
                jobs.extend(parse_jsearch(r.json()))
            finally:
                r.close()
        except Exception as e:
            _warn(f"JSearch -> {type(e).__name__}", warnings)
            continue
    return jobs


def fetch_serpapi(
    queries: list[str],
    cfg: dict,
    session: requests.Session | None = None,
    *,
    warnings: list[str] | None = None,
) -> list[Job]:
    """Fetch from SerpAPI Google Jobs. Returns [] with warning if key missing or quota exceeded."""
    api_key = (os.getenv("SERPAPI_API_KEY") or "").strip()
    if not api_key:
        _warn("SERPAPI_API_KEY missing, skipped", warnings)
        return []
    if not queries:
        return []

    api_cfg = _api_cfg(cfg, "serpapi")
    gl = _as_str(api_cfg.get("gl") or api_cfg.get("country")).lower() or "in"
    hl = _as_str(api_cfg.get("hl")).lower() or "en"
    max_queries = _safe_pos_int(api_cfg.get("max_queries_per_run"), len(queries))

    sess = session or requests
    jobs: list[Job] = []
    for q in list(queries)[:max_queries]:
        if not isinstance(q, str) or not q.strip():
            continue
        params = {
            "engine": "google_jobs",
            "q": q.strip(),
            "gl": gl,
            "hl": hl,
            "api_key": api_key,
        }
        try:
            r = sess.get("https://serpapi.com/search", params=params, headers=UA, timeout=TIMEOUT)
            try:
                if r.status_code in (401, 402, 403, 429):
                    _warn(f"SerpAPI HTTP {r.status_code}, skipped remaining queries", warnings)
                    return jobs
                if r.status_code != 200:
                    _warn(f"SerpAPI HTTP {r.status_code}", warnings)
                    continue
                jobs.extend(parse_serpapi(r.json()))
            finally:
                r.close()
        except Exception as e:
            _warn(f"SerpAPI -> {type(e).__name__}", warnings)
            continue
    return jobs


def fetch_all(companies: Iterable[dict], sleep: float = 0.0, max_workers: int = 10) -> list[Job]:
    comp_list = [c for c in companies if isinstance(c, dict) and c.get("ats") and c.get("slug")]
    if not comp_list:
        return []

    jobs: list[Job] = []
    if max_workers <= 1:
        with requests.Session() as session:
            for c in comp_list:
                got = fetch_board(c["ats"], c["slug"], c.get("name"), session=session)
                if got:
                    print(f"  {c.get('name') or c['slug']:<28} {len(got):>4} jobs  ({c['ats']})")
                jobs.extend(got)
                if sleep > 0:
                    time.sleep(sleep)
        return jobs

    def _fetch_one(c: dict) -> tuple[dict, list[Job]]:
        got = fetch_board(c["ats"], c["slug"], c.get("name"))
        return c, got

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_fetch_one, c) for c in comp_list]
        for f in concurrent.futures.as_completed(futures):
            c, got = f.result()
            if got:
                print(f"  {c.get('name') or c['slug']:<28} {len(got):>4} jobs  ({c['ats']})")
            jobs.extend(got)

    return jobs


def fetch_configured(cfg: dict, companies: list[dict]) -> tuple[list[Job], dict[str, Any]]:
    """Fetch from all configured sources. Returns (jobs, source_counts)."""
    cfg_dict = cfg if isinstance(cfg, dict) else {}
    comp_list = list(companies) if companies else []
    sources = cfg_dict.get("sources") or {}
    if not isinstance(sources, dict):
        sources = {}
    raw_queries = cfg_dict.get("search_queries") or []
    queries = [q for q in raw_queries if isinstance(q, str) and q.strip()] if isinstance(raw_queries, list) else []

    all_jobs: list[Job] = []
    warnings: list[str] = []
    source_counts: dict[str, Any] = {}

    base_ats = {"greenhouse", "lever", "ashby"}
    extra_ats_names = ("workable", "smartrecruiters", "recruitee")
    use_base = bool(sources.get("use_companies_file", True))
    extra_cfg = sources.get("extra_ats") or {}
    if not isinstance(extra_cfg, dict):
        extra_cfg = {}

    allowed_ats: set[str] = set()
    if use_base:
        allowed_ats |= base_ats
    for ats_name in extra_ats_names:
        if extra_cfg.get(ats_name):
            allowed_ats.add(ats_name)
    allowed_ats &= set(ENDPOINTS)

    if allowed_ats:
        filtered_companies = [
            c for c in comp_list
            if isinstance(c, dict) and c.get("ats") in allowed_ats and c.get("slug")
        ]
        try:
            ats_jobs = fetch_all(filtered_companies)
        except Exception as e:
            _warn(f"ATS boards -> {type(e).__name__}", warnings)
            ats_jobs = []
        all_jobs.extend(ats_jobs)
        source_counts["ats_boards"] = len(ats_jobs)

    feeds_cfg = sources.get("feeds") or {}
    if not isinstance(feeds_cfg, dict):
        feeds_cfg = {}
    apis_cfg = sources.get("search_apis") or {}
    if not isinstance(apis_cfg, dict):
        apis_cfg = {}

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

        for api_name, api_fn in (
            ("adzuna", fetch_adzuna),
            ("jsearch", fetch_jsearch),
            ("serpapi", fetch_serpapi),
        ):
            api_sub = apis_cfg.get(api_name)
            if isinstance(api_sub, dict) and api_sub.get("enabled"):
                try:
                    got = api_fn(queries, cfg_dict, session, warnings=warnings)
                except Exception as e:
                    _warn(f"{api_name} -> {type(e).__name__}", warnings)
                    got = []
                all_jobs.extend(got)
                source_counts[api_name] = len(got)

    source_counts["warnings"] = warnings
    return all_jobs, source_counts
