"""Deterministic filter that runs BEFORE any LLM call.

This is the whole cost story: ~2000 raw jobs -> ~40 candidates for ~0 rupees,
so Claude only ever reads jobs that already passed title + location + freshness.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .fetch import Job

REMOTE_HINTS = ("remote", "anywhere", "work from home", "wfh")
GLOBAL_REMOTE_WORDS = {"remote", "global", "globally", "worldwide", "anywhere",
                       "work", "from", "home", "wfh", "fully", "international"}

_TRACKING_PARAMS = frozenset({
    "ref", "source", "src", "fbclid", "gclid", "gh_src", "trk", "tracking",
    "referrer", "via", "campaign", "medium", "mc_cid", "mc_eid", "igshid",
    "_hsenc", "_hsmi", "lever-origin", "lever-source",
})

_COMPANY_SUFFIXES = frozenset({
    "pvt", "private", "ltd", "limited", "llc", "llp", "inc", "incorporated",
    "corp", "corporation", "plc", "gmbh", "co", "company", "india",
    "technologies", "technology", "solutions", "systems", "software",
})

_LEGAL_SUFFIXES = frozenset({
    "pvt", "private", "ltd", "limited", "llc", "llp", "inc", "incorporated",
    "corp", "corporation", "plc", "gmbh", "co", "company", "india",
})

_RANGE_SEP = r"(?:-|–|—|to)"
_FOREIGN_CUR_TOKEN = (
    r"(?:(?<![a-zA-Z])(?:us|ca|au|nz|sg|hk)\s*[$]|[$€£¥₩]"
    r"|\b(?:usd|eur|gbp|cad|aud|sgd|chf|jpy|aed|sar|myr|pln|sek|nok|dkk|czk|brl|mxn|zar|nzd|hkd|cny|twd)(?![a-zA-Z]))"
)
_FOREIGN_PREFIX_RE = re.compile(
    rf"{_FOREIGN_CUR_TOKEN}\s*\d[\d,]*(?:\.\d+)?\s*(?:k|m|b|l)?\b"
    rf"(?:\s*{_RANGE_SEP}\s*(?:{_FOREIGN_CUR_TOKEN}\s*)?\d[\d,]*(?:\.\d+)?\s*(?:k|m|b|l)?\b)?",
    re.IGNORECASE,
)
_FOREIGN_PERIOD = (
    r"(?:(?:\/|\b(?:per|a)\s+)\s*(?:month|mo\b|pm\b|year|yr\b|annum|week|wk\b|day|hr\b|hour)"
    r"|p\.?a\.?(?![a-z0-9_])|p\.?m\.?(?![a-z0-9_])|(?:monthly|annually|yearly|weekly|hourly)\b)"
)
_FOREIGN_SUFFIX_RE = re.compile(
    r"\b\d[\d,]*(?:\.\d+)?(?:\s*(?:k|m|b))?"
    rf"(?:\s*{_RANGE_SEP}\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:k|m|b))?)?"
    rf"(?:\s*{_FOREIGN_PERIOD})?"
    r"\s*(?:[$€£¥₩]|(?<![a-zA-Z])(?:usd|eur|gbp|cad|aud|sgd|chf|jpy|aed|sar|myr|pln|sek|nok|dkk|czk|brl|mxn|zar|nzd|hkd|cny|twd)\b)",
    re.IGNORECASE,
)
# Preserve unknown uppercase currency codes without mistaking compensation labels for currencies.
_UNKNOWN_CURRENCY_PREFIX_RE = re.compile(
    rf"\b(?!INR\b|LPA\b|CTC\b)[A-Z]{{3}}\s*\d[\d,]*(?:\.\d+)?\s*(?:k|m|b|l)?\b"
    rf"(?:\s*{_RANGE_SEP}\s*(?:[A-Z]{{3}}\s*)?\d[\d,]*(?:\.\d+)?\s*(?:k|m|b|l)?\b)?"
)
_UNKNOWN_CURRENCY_SUFFIX_RE = re.compile(
    r"\b\d[\d,]*(?:\.\d+)?(?:\s*(?:k|m|b|l))?\s+(?!INR\b|LPA\b|CTC\b)[A-Z]{3}\b"
)

_INR_CUR = r"(?:₹|(?<![a-zA-Z])(?:rs\.?|inr))"
_ANN_UNIT = r"(?:per\s*(?:annum|year|yr)|a\s*year|annually|yearly|p\.?a\.?|\/\s*(?:year|yr|annum))(?![a-z0-9_])"
_ANNUAL_CONTEXT_PREFIX_RE = re.compile(
    r"\b(?:ctc|salary\s+package|annual(?:ly)?\s+(?:salary|compensation|pay|package)"
    r"|(?:salary|compensation|pay|package)\s+(?:per\s+annum|per\s+year|annually|yearly))\b"
    r"\s*(?:(?:is|of|around|approximately|estimated\s+at|will\s+be)\s*)?"
    r"(?::|=|-)?\s*$",
    re.IGNORECASE,
)
_WEEK_UNIT = r"(?:(?:\/|\bper\s+|\ba\s+)\s*(?:week|wk)s?\b|weekly\b)"
_MONTH_UNIT_OPT_SEP = (
    r"(?:[ \t]*(?:\/[ \t]*|[ \t]+(?:per|a)[ \t]+)[ \t]*(?:month\b|monthly\b|mo\b|p\.?m\.?(?![a-z0-9_]))"
    r"|[ \t]+(?:monthly\b|p\.?m\.?(?![a-z0-9_])))"
)
_NO_MONTH_AFTER = (
    rf"(?!{_MONTH_UNIT_OPT_SEP}"
    rf"|[ \t]*{_RANGE_SEP}[ \t]*(?:{_INR_CUR}[ \t]*)?\d+(?:\.\d+)?[ \t]*"
    rf"(?:lpa\b|lakhs?\b|lacs?\b|l(?![a-z0-9_]|-[a-zA-Z])){_MONTH_UNIT_OPT_SEP})"
)
_LPA_RE = re.compile(
    rf"(?:{_INR_CUR}\s*)?(?:(\d+(?:\.\d+)?)\s*(?:lpa\b|lakhs?\b|lacs?\b)?\s*{_RANGE_SEP}\s*(?:{_INR_CUR}\s*)?)?"
    rf"(\d+(?:\.\d+)?)\s*(?:lpa\b|lakhs?\b|lacs?\b)(?:\s*{_ANN_UNIT})?{_NO_MONTH_AFTER}",
    re.IGNORECASE,
)
_L_SHORT_RE = re.compile(
    rf"{_INR_CUR}\s*"
    rf"(?:(\d+(?:\.\d+)?)\s*(?:l(?![a-z0-9_]|-[a-zA-Z]))?\s*{_RANGE_SEP}\s*(?:{_INR_CUR}\s*)?)?"
    rf"(\d+(?:\.\d+)?)\s*l(?![a-z0-9_]|-[a-zA-Z])(?:\s*{_ANN_UNIT})?{_NO_MONTH_AFTER}",
    re.IGNORECASE,
)
_NUM_ANN = r"(?:(?:\d{1,3}(?:,\d{2,3})+|\d{5,})(?:\.\d+)?|\d+(?:\.\d+)?\s*k)"
_ANN_INR_RE = re.compile(
    rf"{_INR_CUR}\s*(?:({_NUM_ANN})\s*{_RANGE_SEP}\s*(?:{_INR_CUR}\s*)?)?({_NUM_ANN})\s*{_ANN_UNIT}",
    re.IGNORECASE,
)
_ANN_INR_SUFFIX_RE = re.compile(
    rf"\b(?:({_NUM_ANN})(?:\s*{_INR_CUR})?\s*{_RANGE_SEP}\s*)?({_NUM_ANN})[ \t]*{_INR_CUR}[ \t]*{_ANN_UNIT}",
    re.IGNORECASE,
)

# Conditional future pay (PPO, conversion offers) is not the pay for the role
# being advertised. Mask it before parsing so it cannot satisfy the current
# stipend floor or be compared against the annual floor.
_FUTURE_PAY_RE = re.compile(
    r"\b(?:PPO|pre[- ]?placement\s+offer"
    r"|post[- ]?internship\s+(?:salary|pay|ctc|compensation)"
    r"|salary\s+after\s+conversion"
    r"|full[- ]?time\s+(?:offer|conversion)"
    r"|conversion\s+to\s+full[- ]?time)\b"
    r"[^;\n)]{0,80}?\d[\d,]*(?:\.\d+)?\s*(?:lpa|lakhs?|lacs?|k|m|cr)?"
    r"[^\n]*?(?=[.!?](?:\s|$)|\bcurrent\s+(?:stipend|salary|pay)\b"
    r"|\b(?:stipend|salary|pay)\s*(?::|-|is\b|of\b|₹|rs\.?(?![a-z])|inr\b)"
    r"(?![^;\n.!?]{0,80}\bafter\s+conversion\b)|\n|$)",
    re.IGNORECASE,
)

# "Unpaid" only means the role/stipend is unpaid. A benefit such as "unpaid
# leave" must not zero out a stated stipend.
_UNPAID_ROLE_RE = re.compile(
    r"\b(?:this\s+|the\s+)?(?:internship|role|position|job|opportunity|placement)"
    r"\s+(?:is|will\s+be|would\s+be)\s+unpaid\b"
    r"|\bunpaid\s+(?:internship|role|position|job|opportunity|placement)\b"
    r"|\b(?:stipend|salary|compensation|pay|remuneration)\s*[:\-]?\s*(?:is\s+)?unpaid\b"
    r"|\b(?:without|no)\s+(?:a\s+|any\s+)?(?:stipend|salary|compensation|pay|remuneration)\b",
    re.IGNORECASE,
)

_LOCATION_ALIASES = {
    "bengaluru": "bangalore",
    "bombay": "mumbai",
    "madras": "chennai",
    "calcutta": "kolkata",
    "gurgaon": "gurugram",
}


def _normalize_url(url: str | None) -> str:
    if not url or not isinstance(url, str):
        return ""
    raw = url.strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return ""
    if not parts.netloc:
        return ""
    orig_scheme = parts.scheme.lower()
    scheme = "https" if orig_scheme in ("http", "https", "") else orig_scheme
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    if orig_scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif orig_scheme in ("https", "") and netloc.endswith(":443"):
        netloc = netloc[:-4]
    if not netloc:
        return ""
    path = parts.path.rstrip("/")
    kept_params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    ]
    kept_params.sort(key=lambda kv: (kv[0].lower(), kv[0], kv[1]))
    query = urlencode(kept_params, doseq=False)
    fragment = parts.fragment if parts.fragment.startswith("/") else ""
    return urlunsplit((scheme, netloc, path, query, fragment))


def _normalize_company(name: str | None) -> str:
    if not name or not isinstance(name, str):
        return ""
    s = name.lower().strip()
    if not s:
        return ""
    no_parens = re.sub(r"\([^)]*\)", " ", s)
    if no_parens.strip():
        s = no_parens
    tokens = re.sub(r"[^\w\s]|_", " ", s).split()
    if not tokens:
        return ""
    while len(tokens) > 1 and tokens[-1] in _COMPANY_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _normalize_recognition_name(name: str | None) -> str:
    if not name or not isinstance(name, str):
        return ""
    no_parens = re.sub(r"\([^)]*\)", " ", name.lower())
    base = no_parens if no_parens.strip() else name.lower()
    tokens = re.sub(r"[^\w\s]|_", " ", base).split()
    while len(tokens) > 1 and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _normalize_title(title: str | None) -> str:
    if not title or not isinstance(title, str):
        return ""
    cleaned = re.sub(r"[^\w\s+#]|_", " ", title.lower())
    return " ".join(cleaned.split())


def _normalize_location(location: str | None) -> str:
    """Normalize city aliases while retaining every location component."""
    if not location or not isinstance(location, str):
        return ""
    parts = {
        _LOCATION_ALIASES.get(
            " ".join(re.sub(r"[^\w\s]", " ", part.lower()).split()),
            " ".join(re.sub(r"[^\w\s]", " ", part.lower()).split()),
        )
        for part in re.split(r"[,;/()]", location)
        if part.strip()
    }
    return " ".join(sorted(parts))


def dedupe_jobs(jobs: list[Job], seen_data: dict | None = None) -> list[Job]:
    """Cross-source deduplication keeping the first occurrence across three keys:
    1. Exact job_id match
    2. Normalized URL match
    3. Normalized (company, title, location) match

    The location is required for tier 3. Two openings with the same title at the
    same employer but different locations are separate requisitions, not a
    duplicate, so they must both survive.
    """
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    seen_comp_titles: set[tuple[str, str, str]] = set()
    seen_comp_sources: dict[tuple[str, str, str], set[str]] = {}

    if isinstance(seen_data, dict):
        for jid, row in seen_data.items():
            if isinstance(jid, str):
                jid_clean = jid.strip()
                if jid_clean:
                    seen_ids.add(jid_clean)
            if isinstance(row, dict):
                norm_url = _normalize_url(row.get("url"))
                if norm_url:
                    seen_urls.add(norm_url)
                norm_comp = _normalize_company(row.get("company"))
                norm_title = _normalize_title(row.get("title"))
                norm_loc = _normalize_location(row.get("location"))
                if norm_comp and norm_title:
                    if norm_loc:
                        key = (norm_comp, norm_title, norm_loc)
                        seen_comp_titles.add(key)
                        # Store rows retain the ATS in the stable job_id prefix.
                        source = jid.split(":", 1)[0].lower() if isinstance(jid, str) else ""
                        if source:
                            seen_comp_sources.setdefault(key, set()).add(source)

    kept: list[Job] = []
    for j in jobs:
        jid = j.job_id.strip() if isinstance(j.job_id, str) else ""
        norm_url = _normalize_url(j.url)
        norm_comp = _normalize_company(j.company)
        norm_title = _normalize_title(j.title)
        norm_loc = _normalize_location(j.location)
        source = j.ats.strip().lower() if isinstance(j.ats, str) else ""

        if jid and jid in seen_ids:
            continue
        if norm_url and norm_url in seen_urls:
            continue
        if norm_comp and norm_title:
            key = (norm_comp, norm_title, norm_loc)
            if norm_loc and key in seen_comp_titles:
                # Different IDs on the same board are separate requisitions.
                if not source or source not in seen_comp_sources.get(key, set()):
                    continue
        kept.append(j)
        if jid:
            seen_ids.add(jid)
        if norm_url:
            seen_urls.add(norm_url)
        if norm_comp and norm_title and norm_loc:
            key = (norm_comp, norm_title, norm_loc)
            seen_comp_titles.add(key)
            if source:
                seen_comp_sources.setdefault(key, set()).add(source)

    return kept


def _strip_foreign_currency(text: str) -> str:
    text = _UNKNOWN_CURRENCY_PREFIX_RE.sub(" ", text)
    text = _UNKNOWN_CURRENCY_SUFFIX_RE.sub(" ", text)
    text = _FOREIGN_PREFIX_RE.sub(" ", text)
    return _FOREIGN_SUFFIX_RE.sub(" ", text)


def _strip_future_pay(text: str) -> str:
    return _FUTURE_PAY_RE.sub(" ", text)


def _has_foreign_currency(text: str | None) -> bool:
    if not text or not isinstance(text, str):
        return False
    return bool(
        _FOREIGN_PREFIX_RE.search(text)
        or _FOREIGN_SUFFIX_RE.search(text)
        or _UNKNOWN_CURRENCY_PREFIX_RE.search(text)
        or _UNKNOWN_CURRENCY_SUFFIX_RE.search(text)
    )


def _parse_ann_num(raw: str | None) -> float:
    if not raw:
        return 0.0
    s = raw.strip().lower().replace(",", "")
    if s.endswith("k"):
        return float(s[:-1].strip()) * 1000.0
    return float(s)


def _extract_annual_from_text(text: str) -> float | None:
    if not text or not text.strip():
        return None
    text = _strip_future_pay(text)
    text = _strip_foreign_currency(text)

    # 1. LPA / Lakhs / Lacs (single or range, optional ₹/Rs./INR)
    for lpa_m in _LPA_RE.finditer(text):
        match_text = lpa_m.group(0)
        is_lpa = bool(re.search(r"\blpa\b", match_text, re.IGNORECASE))
        has_annual_unit = bool(re.search(_ANN_UNIT, match_text, re.IGNORECASE))
        before = text[:lpa_m.start()]
        has_annual_context = bool(_ANNUAL_CONTEXT_PREFIX_RE.search(before))
        if is_lpa or has_annual_unit or has_annual_context:
            v1 = float(lpa_m.group(1)) if lpa_m.group(1) else 0.0
            v2 = float(lpa_m.group(2))
            return max(v1, v2) * 100000.0

    # 2. Currency-prefixed 'L' shorthand requires annual context.
    for l_short_m in _L_SHORT_RE.finditer(text):
        match_text = l_short_m.group(0)
        before = text[:l_short_m.start()]
        has_annual_unit = bool(re.search(_ANN_UNIT, match_text, re.IGNORECASE))
        has_annual_context = bool(_ANNUAL_CONTEXT_PREFIX_RE.search(before))
        if has_annual_unit or has_annual_context:
            v1 = float(l_short_m.group(1)) if l_short_m.group(1) else 0.0
            v2 = float(l_short_m.group(2))
            return max(v1, v2) * 100000.0

    # 3. Explicit annual INR amounts (e.g. "INR 480000 per annum", "₹ 3,60,000 p.a.", "₹400,000 - ₹600,000/yr")
    ann_m = _ANN_INR_RE.search(text)
    if ann_m:
        v1 = _parse_ann_num(ann_m.group(1))
        v2 = _parse_ann_num(ann_m.group(2))
        return max(v1, v2)

    # 4. Suffix-currency annual INR amounts (e.g. "4,00,000 INR/yr", "4,00,000 - 6,00,000 INR/yr")
    ann_suf_m = _ANN_INR_SUFFIX_RE.search(text)
    if ann_suf_m:
        v1 = _parse_ann_num(ann_suf_m.group(1))
        v2 = _parse_ann_num(ann_suf_m.group(2))
        return max(v1, v2)

    return None


def _build_recognized_set(names: Any) -> set[str]:
    if not names:
        return set()
    if isinstance(names, str):
        items = [names]
    elif isinstance(names, (list, tuple, set, frozenset)):
        items = list(names)
    else:
        return set()

    return {
        normalized
        for entry in items
        if isinstance(entry, str)
        if (normalized := _normalize_recognition_name(entry))
    }


def _build_recognized_compact_set(recognized_set: set[str]) -> set[str]:
    return {
        compact
        for name in recognized_set
        if (compact := re.sub(r"[^a-z0-9]", "", name))
    }


def _is_recognized(
    company: str | None,
    recognized_set: set[str],
    recognized_compact_set: set[str] | None = None,
) -> bool:
    """Match exact normalized employer names, including legal suffix variants."""
    if not company or not isinstance(company, str) or not recognized_set:
        return False
    comp_norm = _normalize_recognition_name(company)
    if not comp_norm:
        return False
    comp_compact = re.sub(r"[^a-z0-9]", "", comp_norm)
    compact_names = (
        recognized_compact_set
        if recognized_compact_set is not None
        else _build_recognized_compact_set(recognized_set)
    )
    return comp_norm in recognized_set or comp_compact in compact_names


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
    if _UNPAID_ROLE_RE.search(cleaned):
        return 0.0

    # Mask conditional future pay before looking for the current stipend.
    text = _strip_future_pay(text)

    # Mask non-INR currency spans so foreign pay (e.g. "$5000/month") never leaks as INR
    text = _strip_foreign_currency(text)

    # Compare fortnightly compensation to monthly floors as a monthly average.
    fortnightly_range_pattern = re.compile(
        rf"(?:(?:\bstipend\b|\bsalary\b)\s*(?:[:\-]\s*|of\b\s*)?)?(?:{_INR_CUR})?\s*"
        rf"(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:{_INR_CUR})?\s*{_RANGE_SEP}\s*"
        rf"(?:{_INR_CUR})?\s*(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:{_INR_CUR})?\s*"
        rf"(?:(?:\/|\s*per|\s+a)\s*)?fortnight(?:ly)?\b",
        re.IGNORECASE,
    )
    for fortnightly_range in fortnightly_range_pattern.finditer(text):
        amounts = []
        for value, thousands in (
            (fortnightly_range.group(1), fortnightly_range.group(2)),
            (fortnightly_range.group(3), fortnightly_range.group(4)),
        ):
            amount = float(value.replace(",", ""))
            amounts.append(amount * (1000.0 if thousands else 1.0))
        has_label = bool(re.search(r"\b(stipend|salary)\b", fortnightly_range.group(0), re.IGNORECASE))
        has_currency = bool(re.search(_INR_CUR, fortnightly_range.group(0), re.IGNORECASE))
        has_k_suffix = fortnightly_range.group(2) is not None or fortnightly_range.group(4) is not None
        if has_label or has_currency or has_k_suffix or max(amounts) >= 1000.0:
            return max(amounts) * 26.0 / 12.0

    fortnightly_pattern = re.compile(
        rf"(?:(?:\bstipend\b|\bsalary\b)\s*(?:[:\-]\s*|of\b\s*)?)?(?:{_INR_CUR})?\s*"
        rf"(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:{_INR_CUR})?\s*"
        rf"(?:(?:\/|\s*per|\s+a)\s*)?fortnight(?:ly)?\b",
        re.IGNORECASE,
    )
    for fortnightly in fortnightly_pattern.finditer(text):
        amount = float(fortnightly.group(1).replace(",", ""))
        if fortnightly.group(2):
            amount *= 1000.0
        has_label = bool(re.search(r"\b(stipend|salary)\b", fortnightly.group(0), re.IGNORECASE))
        has_currency = bool(re.search(_INR_CUR, fortnightly.group(0), re.IGNORECASE))
        has_k_suffix = fortnightly.group(2) is not None
        if has_label or has_currency or has_k_suffix or amount >= 1000.0:
            return amount * 26.0 / 12.0

    weekly_range_pattern = re.compile(
        rf"(?:(?:\bstipend\b|\bsalary\b)\s*(?:[:\-]\s*|of\b\s*)?)?(?:{_INR_CUR})?\s*"
        rf"(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:{_INR_CUR})?\s*{_RANGE_SEP}\s*"
        rf"(?:{_INR_CUR})?\s*(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:{_INR_CUR})?\s*"
        rf"{_WEEK_UNIT}",
        re.IGNORECASE,
    )
    for weekly_range in weekly_range_pattern.finditer(text):
        amounts = []
        for value, thousands in (
            (weekly_range.group(1), weekly_range.group(2)),
            (weekly_range.group(3), weekly_range.group(4)),
        ):
            amount = float(value.replace(",", ""))
            amounts.append(amount * (1000.0 if thousands else 1.0))
        has_label = bool(re.search(r"\b(stipend|salary)\b", weekly_range.group(0), re.IGNORECASE))
        has_currency = bool(re.search(_INR_CUR, weekly_range.group(0), re.IGNORECASE))
        has_k_suffix = weekly_range.group(2) is not None or weekly_range.group(4) is not None
        if has_label or has_currency or has_k_suffix or max(amounts) >= 1000.0:
            return max(amounts) * 52.0 / 12.0

    weekly_pattern = re.compile(
        rf"(?:(?:\bstipend\b|\bsalary\b)\s*(?:[:\-]\s*|of\b\s*)?)?(?:{_INR_CUR})?\s*"
        rf"(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:{_INR_CUR})?\s*{_WEEK_UNIT}",
        re.IGNORECASE,
    )
    for weekly in weekly_pattern.finditer(text):
        amount = float(weekly.group(1).replace(",", ""))
        if weekly.group(2):
            amount *= 1000.0
        has_label = bool(re.search(r"\b(stipend|salary)\b", weekly.group(0), re.IGNORECASE))
        has_currency = bool(re.search(_INR_CUR, weekly.group(0), re.IGNORECASE))
        if has_label or has_currency or weekly.group(2) or amount >= 1000.0:
            return amount * 52.0 / 12.0

    # 0. Explicit monthly lakh amount: "Stipend: ₹1 lakh per month", "1.2 lakhs/month"
    monthly_lakh_m = re.search(
        rf"(?:{_INR_CUR})?\s*(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|l(?![a-z0-9_]|-[a-zA-Z]))\s*"
        rf"(?:\/|\s*per|\s*a)\s*(?:month|monthly\b|mo\b|p\.?m\.?(?![a-z0-9_]))",
        text, re.IGNORECASE)
    if monthly_lakh_m:
        return float(monthly_lakh_m.group(1)) * 100000.0

    # 1. Monthly compensation range (e.g. Stipend: 25,000 - 35,000 / month, 25k to 35k pm)
    # Must have explicit compensation indicators (stipend/salary prefix, currency, 'k', or /month)
    # and numbers must not be confused with duration (3 - 6 months) or experience (1 - 3 years).
    range_candidates = []
    skipped_ann_spans: list[tuple[int, int]] = []
    for m in re.finditer(
        rf"(?:(?:\bstipend\b|\bsalary\b)\s*[:\-]?)?\s*(?:{_INR_CUR})?\s*(?<![\d.])(\d+[\d,]*(?:\.\d+)?)\s*(k)?(?:\s*{_INR_CUR})?\s*{_RANGE_SEP}\s*(?:{_INR_CUR})?\s*(\d+[\d,]*(?:\.\d+)?)\s*(k)?(?:\s*{_INR_CUR})?\s*(?:(?:\/|\s*per|\s+a)?\s*(?:month|monthly\b|mo\b|p\.?m\.?(?![a-z0-9_])))?",
        text, re.IGNORECASE):
        if re.match(r"\s*(?:" + _ANN_UNIT + "|" + _WEEK_UNIT + r")", text[m.end():], re.IGNORECASE):
            skipped_ann_spans.append((m.start(), m.end()))
            continue
        has_label = bool(re.search(r"\b(stipend|salary)\b", m.group(0), re.IGNORECASE))
        has_cur = bool(re.search(_INR_CUR, m.group(0), re.IGNORECASE))
        has_freq = bool(re.search(r"(?:\/|\s*per|\s+a)\s*(?:month|monthly\b|mo\b|p\.?m\.?(?![a-z0-9_]))|\b(?:monthly|pm)\b|\bp\.m\.", m.group(0), re.IGNORECASE))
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

    # 2. Stipend with explicit label (e.g. "Stipend: ₹30,000", "Stipend: 35k", "Stipend of 30,000 INR")
    # Strictly connect label with delimiter/currency to avoid matching random words ("Top 30 students")
    for m in re.finditer(
        rf"\bstipend\b\s*(?:of|is|:|-)?\s*(?:{_INR_CUR})?\s*(\d+[\d,]*(?:\.\d+)?)\s*(k\b)?(?:\s*{_INR_CUR})?\s*(?:(?:\/|\s*per|\s+a)?\s*(?:month|monthly\b|mo\b|p\.?m\.?(?![a-z0-9_])))?",
        text, re.IGNORECASE):
        if any(s <= m.start() < e for s, e in skipped_ann_spans):
            continue
        if re.match(
            rf"\s*(?:{_ANN_UNIT}|{_RANGE_SEP}\s*(?:{_INR_CUR}\s*)?\d+[\d,]*(?:\.\d+)?\s*(?:k\b)?(?:\s*{_INR_CUR})?\s*{_ANN_UNIT})",
            text[m.end():], re.IGNORECASE):
            continue
        if re.match(
            r"\s*(?:lakhs?|lacs?|lpa\b|l(?![a-z0-9_]|-[a-zA-Z]))",
            text[m.end():], re.IGNORECASE):
            continue
        val = float(m.group(1).replace(",", ""))
        if m.group(2):
            val *= 1000.0
        if val >= 0.0:
            return val

    # 3. Explicit monthly currency: "₹30,000 / month", "Rs. 40,000 pm", "INR 50,000 per month"
    monthly_cur_m = re.search(
        rf"(?:{_INR_CUR})\s*(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:\/|\s*per|\s+a)?\s*(?:month|monthly\b|mo\b|p\.?m\.?(?![a-z0-9_]))",
        text, re.IGNORECASE)
    if monthly_cur_m:
        val = float(monthly_cur_m.group(1).replace(",", ""))
        if monthly_cur_m.group(2):
            val *= 1000.0
        if val >= 1000.0:
            return val

    # 4. Explicit monthly rate with 'k' or amount >= 1000: "35k/month", "35000 / month"
    # Bare numbers < 100 without 'k' (e.g. "30 per month") are non-compensation counts.
    monthly_num_m = re.search(
        r"\b(\d+[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:\/|\s*per|\s+a)\s*(?:month|mo\b|p\.?m\.?(?![a-z0-9_]))",
        text, re.IGNORECASE)
    if monthly_num_m:
        val = float(monthly_num_m.group(1).replace(",", ""))
        if monthly_num_m.group(2):
            val *= 1000.0
        if val >= 1000.0:
            return val

    # 5. Annual INR expressions (LPA, Lakhs/Lacs, ₹..L shorthand, ₹.. per annum/p.a./yr)
    # Checked after explicit monthly stipends so mixed postings (e.g. "₹30,000/mo (PPO 3.0 LPA)")
    # report the explicit monthly stipend rather than PPO/12.
    annual = _extract_annual_from_text(text)
    if annual is not None:
        return annual / 12.0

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


def extract_annual(salary: str | None, description: str | None) -> float | None:
    """Parse annual compensation in INR from salary summary or JD text.

    Extracts only explicitly annual INR expressions (never multiplies monthly
    stipends by 12).
    """
    if salary and salary.strip():
        val = _extract_annual_from_text(salary)
        if val is not None:
            return val
    if description and description.strip():
        return _extract_annual_from_text(description)
    return None


def _is_india_timezone_offset(value: Any) -> bool:
    normalized = str(value).strip().lower()
    if normalized in {
        "asia/kolkata", "asia/calcutta", "india standard time",
    }:
        return True
    normalized = re.sub(r"^(?:utc|gmt)", "", normalized).strip()
    clock = re.fullmatch(r"([+-]?)(\d{1,2}):(\d{2})", normalized)
    if clock:
        sign = -1 if clock.group(1) == "-" else 1
        offset = sign * (int(clock.group(2)) + int(clock.group(3)) / 60)
    else:
        try:
            offset = float(normalized)
        except ValueError:
            return False
    return offset == 5.5


def _matches_any_location(value: str, patterns: list[str]) -> bool:
    return any(
        re.search(r"(?<!\w)" + re.escape(pattern) + r"(?!\w)", value)
        for pattern in patterns
    )


def prefilter(jobs: list[Job], cfg: dict, *, stats_out: dict[str, int] | None = None) -> list[Job]:
    inc = cfg.get("include_titles") or [r"."]
    exc = cfg.get("exclude_titles") or []
    locs = [l.lower() for l in (cfg.get("locations") or [])]
    raw_unstated_locs = cfg.get("allow_unstated_locations")
    unstated_locs = (
        [l.strip().lower() for l in raw_unstated_locs if isinstance(l, str) and l.strip()]
        if isinstance(raw_unstated_locs, (list, tuple, set, frozenset))
        else [raw_unstated_locs.strip().lower()] if isinstance(raw_unstated_locs, str) and raw_unstated_locs.strip()
        else []
    )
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

    min_annual_raw = cfg.get("min_annual")
    try:
        min_annual = float(min_annual_raw) if min_annual_raw is not None else None
    except (ValueError, TypeError):
        min_annual = None

    recognized_raw = cfg.get("recognized_companies")
    recognized_set = _build_recognized_set(recognized_raw) if recognized_raw is not None else None
    recognized_compact_set = (
        _build_recognized_compact_set(recognized_set)
        if recognized_set is not None else set()
    )

    kept, stats = [], {"title": 0, "location": 0, "age": 0}
    for j in jobs:
        title = j.title or ""

        if internship_only:
            internship_pattern = r"\b(intern(?:ship)?|trainee|apprentice)\b"
            internship_role = bool(
                re.search(internship_pattern, title, re.IGNORECASE)
                or re.search(
                    internship_pattern,
                    j.employment_type or "",
                    re.IGNORECASE,
                )
            )
            if not internship_role:
                stats["title"] += 1
                continue

        if not _any_match(inc, title) or (exc and _any_match(exc, title)):
            stats["title"] += 1
            continue

        location = (j.location or "").lower().strip()
        if locs:
            location_restrictions = getattr(j, "location_restrictions", ())
            timezone_restrictions = getattr(j, "timezone_restrictions", ())
            country_unrestricted = bool(location_restrictions) and all(
                set(re.findall(r"[a-z]+", str(part).lower())) <= GLOBAL_REMOTE_WORDS
                for part in location_restrictions
            )
            country_allowed = (
                not location_restrictions or country_unrestricted
                or any(_matches_any_location(str(part).lower(), locs) for part in location_restrictions)
            )
            timezone_allowed = True
            if timezone_restrictions:
                timezone_allowed = any(
                    _is_india_timezone_offset(offset)
                    for offset in timezone_restrictions
                )
            local = _matches_any_location(location, locs)
            remote = any(h in location or h in title.lower() for h in REMOTE_HINTS)
            location_words = set(re.findall(r"[a-z]+", location))
            # A foreign country named alongside "remote" is still a country
            # restriction. Accept the configured region or unrestricted remote.
            unrestricted = not location_words or location_words <= GLOBAL_REMOTE_WORDS
            eligible_local = local and country_allowed and timezone_allowed
            eligible_remote = (
                allow_remote and remote and unrestricted
                and country_allowed and timezone_allowed
            )
            if not eligible_local and not eligible_remote:
                stats["location"] += 1
                continue

        if cutoff:
            posted = _parse_date(j.posted_at)
            if posted and posted < cutoff:
                stats["age"] += 1
                continue

        if (min_stipend is not None or min_annual is not None
                or require_min_stipend or recognized_set is not None):
            stipend = extract_stipend(j.salary, j.description)
            annual = extract_annual(j.salary, j.description)

            if min_annual is not None and annual is not None and annual < min_annual:
                stats["annual_low"] = stats.get("annual_low", 0) + 1
                continue

            if min_stipend is not None and stipend is not None:
                if stipend < min_stipend:
                    stats["stipend"] = stats.get("stipend", 0) + 1
                    continue
                if not j.salary or extract_stipend(j.salary, None) is None:
                    j.salary = f"₹{int(stipend):,}/mo"

            # require_min_stipend must work even without a numeric floor.
            if require_min_stipend and (stipend is None or stipend <= 0) and (
                annual is None or annual <= 0
            ):
                stats["stipend"] = stats.get("stipend", 0) + 1
                continue

            if stipend is None and annual is None:
                if recognized_set is not None:
                    if _is_recognized(j.company, recognized_set, recognized_compact_set):
                        if not j.salary or not _has_foreign_currency(j.salary):
                            j.salary = "Unstated (Recognized Co.)"
                    elif unstated_locs and _matches_any_location(location, unstated_locs):
                        if not j.salary or not _has_foreign_currency(j.salary):
                            j.salary = "Unstated"
                    else:
                        stats["unrecognized_no_pay"] = stats.get("unrecognized_no_pay", 0) + 1
                        continue

        kept.append(j)

    drop_info = f"title={stats['title']} location={stats['location']} stale={stats['age']}"
    if "stipend" in stats:
        drop_info += f" stipend={stats['stipend']}"
    if "annual_low" in stats:
        drop_info += f" annual_low={stats['annual_low']}"
    if "unrecognized_no_pay" in stats:
        drop_info += f" unrecognized_no_pay={stats['unrecognized_no_pay']}"
    print(f"  prefilter: {len(jobs)} -> {len(kept)} (dropped {drop_info})")
    if stats_out is not None:
        stats_out.clear()
        stats_out.update(stats)
    return kept
