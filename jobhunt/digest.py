"""Build the daily HTML digest. Inline CSS only — Gmail strips <style> blocks."""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .fetch import Job

BG = "#0d120e"
CARD = "#18201a"
LINE = "#273329"
TEXT = "#f1f5f2"
MUTED = "#98a89d"
ACCENT = "#b5e853"
DARK_TEXT = "#0b120d"
COVER_BG = "#111813"

_SOURCE_LABELS = {
    "ats_boards": "ATS boards",
    "remotive": "Remotive",
    "himalayas": "Himalayas",
    "arbeitnow": "Arbeitnow",
    "adzuna": "Adzuna",
    "jsearch": "JSearch",
    "serpapi": "SerpAPI",
    "mock": "Mock",
}

_ROLE_PILL_RULES = (
    (re.compile(r"\bintern(?:s|ship)?\b", re.I), "Intern", "background:#1b2a1e;color:#b5e853;border:1px solid #2e4431;"),
    (re.compile(r"\bapprentice(?:s|ship)?\b", re.I), "Apprentice", "background:#1b2a1e;color:#b5e853;border:1px solid #2e4431;"),
    (re.compile(r"\btrainee(?:s|ship)?\b", re.I), "Trainee", "background:#1b2a1e;color:#b5e853;border:1px solid #2e4431;"),
    (re.compile(r"\bentry[\s-]?level\b", re.I), "Entry-Level", "background:#1b2a1e;color:#b5e853;border:1px solid #2e4431;"),
    (re.compile(r"\bpart[\s-]?time\b", re.I), "Part-Time", "background:#1b2a1e;color:#b5e853;border:1px solid #2e4431;"),
)

_LOC_PILL_RULES = (
    (re.compile(r"\b(?:bangalore|bengaluru)\b", re.I), "Bangalore", "background:#16221a;color:#cbd5cd;border:1px solid #273329;"),
    (re.compile(r"\b(?:remote|wfh|work\s+from\s+home)\b", re.I), "Remote", "background:#1d262b;color:#cbd5cd;border:1px solid #2d3b42;"),
    (re.compile(r"\bhybrid\b", re.I), "Hybrid", "background:#2a2416;color:#fbbf24;border:1px solid #4a3d20;"),
)


def _format_score(score: float | None) -> str:
    if isinstance(score, (int, float)) and not isinstance(score, bool):
        return f"{float(score):.1f}"
    return "—"


def _safe_http_url(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    url = value.strip()
    try:
        parsed = urlsplit(url)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return ""
    return url


def _badge(score: float | None) -> str:
    s = float(score) if isinstance(score, (int, float)) and not isinstance(score, bool) else 0.0
    if s >= 6.0:
        bg, fg, label = ACCENT, DARK_TEXT, "High Fit"
    elif s >= 5.0:
        bg, fg, label = "#fbbf24", DARK_TEXT, "Mid Fit"
    else:
        bg, fg, label = LINE, "#cbd5cd", "Low Fit"
    return (f'<span style="display:inline-block;white-space:nowrap;background:{bg};color:{fg};font-weight:700;'
            f'padding:3px 10px;border-radius:999px;font-size:12px;">{s:.1f} / 10 {label}</span>')


def _bullets(items: list[str] | Any) -> str:
    if not items or not isinstance(items, (list, tuple)):
        return ""
    lis = "".join(
        f'<li style="margin:0 0 6px 0;color:{TEXT};font-size:14px;line-height:1.5;">'
        f'{html.escape(str(i))}</li>' for i in items if i is not None and str(i))
    return f'<ul style="margin:8px 0 0 0;padding-left:18px;">{lis}</ul>' if lis else ""


def _section(label: str, body: str) -> str:
    if not body:
        return ""
    return (f'<div style="margin-top:14px;">'
            f'<div style="color:{MUTED};font-size:11px;letter-spacing:.09em;'
            f'text-transform:uppercase;font-weight:700;">{label}</div>{body}</div>')


def _pills(j: Job) -> str:
    title = str(j.title) if j.title is not None else ""
    location = str(j.location) if j.location is not None else ""
    pills: list[str] = []
    base = ("display:inline-block;padding:2px 8px;border-radius:999px;"
            "font-size:11px;font-weight:600;margin:0 6px 4px 0;")
    for pat, label, style in _ROLE_PILL_RULES:
        if pat.search(title):
            pills.append(f'<span style="{base}{style}">{html.escape(label)}</span>')
    for pat, label, style in _LOC_PILL_RULES:
        if pat.search(location):
            pills.append(f'<span style="{base}{style}">{html.escape(label)}</span>')
    return f'<div style="margin-top:6px;">{"".join(pills)}</div>' if pills else ""


def _quick_scan(jobs: list[Job]) -> str:
    if not jobs:
        return ""
    lis: list[str] = []
    for j in jobs:
        title = (str(j.title).strip() if j.title is not None else "") or "Untitled"
        company = (str(j.company).strip() if j.company is not None else "") or "—"
        score_str = _format_score(j.score)
        sal_str = (str(j.salary).strip() if j.salary is not None else "") or "Unstated"
        url = _safe_http_url(j.url)
        title_html = html.escape(title)
        if url:
            title_html = f'<a href="{html.escape(url)}" style="color:{ACCENT};text-decoration:none;font-weight:600;">{title_html}</a>'
        rest_html = html.escape(f" @ {company} — {score_str} — {sal_str}")
        lis.append(f'<li style="margin:0 0 4px 0;color:{TEXT};">{title_html}{rest_html}</li>')
    return (
        f'<div style="background:{CARD};border:1px solid {LINE};border-radius:12px;'
        f'padding:14px 18px;margin-bottom:14px;">'
        f'<div style="color:{MUTED};font-size:11px;letter-spacing:.09em;'
        f'text-transform:uppercase;font-weight:700;margin-bottom:8px;">Quick scan</div>'
        f'<ol style="margin:0;padding-left:20px;color:{TEXT};font-size:13px;line-height:1.6;">'
        f'{"".join(lis)}</ol></div>'
    )


def _normalize_warnings(source_counts: dict | None) -> list[str]:
    if not isinstance(source_counts, dict):
        return []
    raw_warnings = source_counts.get("warnings")
    if isinstance(raw_warnings, str):
        items = [raw_warnings]
    elif isinstance(raw_warnings, (list, tuple)):
        items = list(raw_warnings)
    elif isinstance(raw_warnings, (set, frozenset)):
        items = sorted((str(w) for w in raw_warnings if w is not None))
    else:
        return []
    deduped: list[str] = []
    seen: set[str] = set()
    for w in items:
        if not isinstance(w, str) and w is None:
            continue
        text = str(w).strip()
        if text and text not in seen:
            seen.add(text)
            deduped.append(text)
    return deduped


def _format_source_stats(source_counts: dict | None) -> tuple[str, list[str]]:
    if not isinstance(source_counts, dict):
        return "", []
    parts: list[str] = []
    for k, v in source_counts.items():
        if k == "warnings":
            continue
        if isinstance(v, int) and not isinstance(v, bool):
            key = str(k)
            label = _SOURCE_LABELS.get(key) or key.replace("_", " ").strip().title()
            parts.append(f"{html.escape(label)} ({v:,})")
    warnings = _normalize_warnings(source_counts)
    summary = f"Sources: {' · '.join(parts)}" if parts else ""
    return summary, warnings


_VERDICT_BADGES = {
    "met": ("MET", "background:#1b2a1e;color:#b5e853;border:1px solid #2e4431;"),
    "meets": ("MET", "background:#1b2a1e;color:#b5e853;border:1px solid #2e4431;"),
    "partial": ("PARTIAL", "background:#2a2416;color:#fbbf24;border:1px solid #4a3d20;"),
    "missing": ("MISSING", "background:#2d1717;color:#f87171;border:1px solid #5a2727;"),
    "gap": ("MISSING", "background:#2d1717;color:#f87171;border:1px solid #5a2727;"),
    "unknown": ("UNKNOWN", "background:#1e2420;color:#cbd5cd;border:1px solid #2d3830;"),
}


def _evidence_list(evidence_items: list[Any]) -> str:
    rows: list[str] = []
    for e in evidence_items:
        if not isinstance(e, dict):
            continue
        verdict = str(e.get("verdict") or e.get("status") or "unknown").strip().lower()
        label, badge_style = _VERDICT_BADGES.get(verdict, _VERDICT_BADGES["unknown"])
        pill = (
            f'<span style="display:inline-block;padding:1px 7px;border-radius:999px;'
            f'font-size:10px;font-weight:700;letter-spacing:.04em;margin-right:6px;{badge_style}">'
            f'{label}</span>'
        )
        req = html.escape(str(e.get("requirement") or ""))
        field = html.escape(str(e.get("profile_field") or ""))
        ev = html.escape(str(e.get("candidate_evidence") or "Not stated; confirm this."))
        rows.append(
            f'<li style="margin:0 0 8px 0;color:{TEXT};font-size:13px;line-height:1.5;overflow-wrap:anywhere;">'
            f'{pill}<strong>JD:</strong> {req} <span style="color:{MUTED};">| Profile ({field}):</span> {ev}</li>'
        )
    return f'<ul style="margin:8px 0 0 0;padding-left:18px;">{"".join(rows)}</ul>' if rows else ""


def _card(j: Job) -> str:
    d = j.draft if isinstance(j.draft, dict) else {}
    title = str(j.title) if j.title is not None else ""
    company = str(j.company) if j.company is not None else ""
    location = str(j.location) if j.location is not None else ""
    ats = str(j.ats) if j.ats is not None else ""
    url = _safe_http_url(j.url)
    job_id = str(j.job_id) if j.job_id is not None else ""
    posted_at = str(j.posted_at).strip() if j.posted_at is not None else ""
    reason = str(j.reason) if j.reason is not None else ""
    sal = str(j.salary).strip() if j.salary is not None else ""

    meta = " · ".join(x for x in [company, location or "—", ats] if x)

    para = lambda t: (f'<p style="margin:8px 0 0 0;color:{TEXT};font-size:14px;'
                      f'line-height:1.6;">{html.escape(str(t))}</p>') if t else ""

    salary_html = (
        f'<div style="color:{MUTED if "unstated" in sal.lower() else TEXT};'
        f'font-size:13px;font-weight:600;margin-top:6px;">💰 {html.escape(sal)}</div>'
    ) if sal else ""
    pills_html = _pills(j)

    cover = str(d.get("cover_note")) if d.get("cover_note") is not None else ""
    assessment = j.assessment if isinstance(j.assessment, dict) else {}
    status = {"eligible": "Good fit on the checked requirements",
              "uncertain": "Conditional match — confirm requirements before applying",
              "ineligible": "Does not meet a stated requirement"}.get(str(assessment.get("eligibility")), "")
    evidence_items = assessment.get("evidence", []) if isinstance(assessment.get("evidence"), list) else []
    evidence_html = _evidence_list(evidence_items)
    cover_html = ""
    if cover:
        cover_html = _section("Cover note (edit before sending)",
            f'<div style="margin-top:8px;padding:12px;background:{COVER_BG};'
            f'border:1px solid {LINE};border-radius:8px;color:{TEXT};font-size:14px;'
            f'line-height:1.6;white-space:pre-wrap;overflow-wrap:anywhere;">{html.escape(cover)}</div>')

    fit_summary = str(d.get("fit_summary")) if d.get("fit_summary") is not None else ""

    apply_link = (
        f'<a href="{html.escape(url)}" style="display:inline-block;background:{ACCENT};'
        f'color:{DARK_TEXT};font-weight:700;font-size:14px;text-decoration:none;'
        f'padding:10px 18px;border-radius:8px;">Open &amp; apply →</a>'
        if url else
        f'<span style="color:{MUTED};font-size:13px;">No valid application link</span>'
    )

    return f"""
<div style="background:{CARD};border:1px solid {LINE};border-radius:12px;padding:18px;margin-bottom:14px;">
  <div style="display:flex;justify-content:space-between;align-items:flex-start;">
    <div style="font-size:17px;font-weight:700;color:{TEXT};">{html.escape(title)}</div>
    <div style="padding-left:12px;">{_badge(j.score)}</div>
  </div>
  <div style="color:{MUTED};font-size:13px;margin-top:5px;">{html.escape(meta)}</div>
  {salary_html}
  {pills_html}
  {para('Board date: ' + posted_at) if posted_at else ''}
  {para(reason)}
  {_section("Eligibility", para(status))}
  {_section("Requirement evidence", evidence_html)}
  {_section("Why it fits", para(fit_summary))}
  {_section("Resume bullets for this role", _bullets(d.get("tailored_bullets", [])))}
  {_section("Requirements to verify", _bullets(d.get("gaps", [])) or (para("No gaps flagged in the checked requirements. Review the full posting.") if assessment else ""))}
  {cover_html}
  {_section("Ask them", _bullets(d.get("questions_to_ask", [])))}
  <div style="margin-top:16px;">
    {apply_link}
    <span style="color:{MUTED};font-size:11px;margin-left:10px;">{html.escape(job_id)}</span>
  </div>
</div>"""


_DROP_LABELS = (
    ("title", "title"),
    ("location", "location"),
    ("age", "age"),
    ("stipend", "stipend"),
    ("annual_low", "annual low"),
    ("unrecognized_no_pay", "unrecognized no pay"),
    ("deduped", "deduped"),
    ("already_seen", "already seen"),
    ("limited", "limit cap"),
    ("screening_failed", "screen failed"),
    ("below_cutoff", "below cutoff"),
    ("near_misses", "near misses"),
    ("overflow", "overflow"),
    ("draft_failed", "draft failed"),
)


def _format_drop_counts(drop_counts: dict[str, int] | None) -> str:
    if not isinstance(drop_counts, dict):
        return ""
    parts: list[str] = []
    seen_keys: set[str] = set()
    for key, label in _DROP_LABELS:
        seen_keys.add(key)
        val = drop_counts.get(key, 0)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            parts.append(f"{label}: {val}")
    for key, val in drop_counts.items():
        if key in seen_keys:
            continue
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            parts.append(f"{str(key).replace('_', ' ')}: {val}")
    text = " · ".join(parts) if parts else "none"
    return f'<div style="margin-top:4px;color:{MUTED};font-size:12px;">Drops: {html.escape(text)}</div>'


def _near_misses_section(near_misses: list[Job] | None) -> str:
    if not near_misses:
        return ""
    rows: list[str] = []
    for j in near_misses:
        title = (str(j.title).strip() if j.title is not None else "") or "Untitled"
        company = (str(j.company).strip() if j.company is not None else "") or "—"
        location = (str(j.location).strip() if j.location is not None else "") or ""
        salary = (str(j.salary).strip() if j.salary is not None else "") or ""
        reason = (str(j.reason).strip() if j.reason is not None else "") or ""
        url = _safe_http_url(j.url)
        title_html = html.escape(title)
        if url:
            title_html = (
                f'<a href="{html.escape(url)}" style="color:{ACCENT};text-decoration:none;'
                f'font-weight:600;">{title_html}</a>'
            )
        meta_parts = [company]
        if location:
            meta_parts.append(location)
        if salary:
            meta_parts.append(salary)
        meta_html = html.escape(" · ".join(meta_parts))
        reason_html = (
            f'<div style="color:{MUTED};font-size:12px;margin-top:3px;line-height:1.4;">'
            f'{html.escape(reason)}</div>'
        ) if reason else ""
        rows.append(
            f'<div style="padding:10px 0;border-top:1px solid {LINE};">'
            f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;">'
            f'<div style="font-size:14px;color:{TEXT};">{title_html}'
            f'<div style="color:{MUTED};font-size:12px;margin-top:2px;">{meta_html}</div>'
            f'{reason_html}</div>'
            f'<div style="flex-shrink:0;">{_badge(j.score)}</div>'
            f'</div></div>'
        )
    return (
        f'<div style="background:{CARD};border:1px solid {LINE};border-radius:12px;'
        f'padding:16px 18px;margin-top:16px;">'
        f'<div style="color:{TEXT};font-size:15px;font-weight:700;">Near misses (5.0–5.9)</div>'
        f'<div style="color:{MUTED};font-size:12px;margin:2px 0 8px 0;">'
        f'Links only — no application kit drafted.</div>'
        f'{"".join(rows)}</div>'
    )


def build(jobs: list[Job], scanned: int, candidates: int, stats: dict, *,
          screened: int | None = None, passed_filters: int | None = None,
          source_counts: dict | None = None,
          screening_failures: int = 0,
          drop_counts: dict[str, int] | None = None,
          near_misses: list[Job] | None = None) -> tuple[str, str]:
    today = datetime.now(timezone.utc).strftime("%d %b %Y")
    outage = has_http_failure(source_counts)
    screening_incomplete = screening_failures > 0
    near_list = list(near_misses or [])
    subject = (
        f"Search incomplete — {today}" if outage or screening_incomplete else
        f"{len(jobs)} job{'s' if len(jobs) != 1 else ''} worth your time — {today}" if jobs else
        f"0 top matches, {len(near_list)} near miss{'es' if len(near_list) != 1 else ''} — {today}"
        if near_list else f"No new matches today — {today}"
    )

    source_summary, warnings = _format_source_stats(source_counts)
    source_lines_html = ""
    if source_summary:
        source_lines_html += f'<div style="margin-top:4px;">{source_summary}</div>'
    for w in warnings:
        source_lines_html += f'<div style="color:#d29922;margin-top:3px;">⚠️ {html.escape(w)}</div>'
    if not outage and any(is_permanent_board_warning(w) for w in warnings):
        source_lines_html += (
            f'<div style="color:{MUTED};font-size:12px;margin-top:3px;">'
            'Tip: run <code>python -m jobhunt check-boards</code> to probe moved or stale boards.'
            '</div>'
        )
    drops_html = _format_drop_counts(drop_counts)
    near_html = _near_misses_section(near_list)

    if jobs:
        body = _quick_scan(jobs) + "".join(_card(j) for j in jobs) + near_html
        if outage:
            body = (
                f'<div style="background:{CARD};border:1px solid #d29922;border-radius:12px;'
                f'padding:12px;color:#d29922;margin-bottom:12px;">'
                "Search incomplete: source failures may have hidden postings.</div>"
                + body
            )
        if screening_incomplete:
            body = (
                f'<div style="background:{CARD};border:1px solid #d29922;border-radius:12px;'
                f'padding:12px;color:#d29922;margin-bottom:12px;">'
                f"Screening incomplete: {screening_failures} posting(s) could not be validated. "
                "They remain eligible for retry.</div>"
                + body
            )
    else:
        incomplete_messages = []
        if outage:
            incomplete_messages.append(
                "Search incomplete: one or more sources failed. "
                "The absence of matches may not reflect available postings."
            )
        if screening_incomplete:
            incomplete_messages.append(
                f"Screening incomplete: {screening_failures} posting(s) could not be validated "
                "and remain eligible for retry."
            )
        if incomplete_messages:
            empty_message = " ".join(incomplete_messages)
        elif near_list:
            empty_message = (
                f"Scanned {scanned} postings; 0 cleared the shortlist threshold today. "
                f"See {len(near_list)} near miss{'es' if len(near_list) != 1 else ''} below."
            )
        else:
            empty_message = (
                f"Scanned {scanned} postings, no new matches in this run. Review your filters or use a refresh "
                "to reconsider previously reviewed jobs."
            )
        body = (f'<div style="background:{CARD};border:1px solid {LINE};border-radius:12px;'
                f'padding:24px;color:{MUTED};font-size:14px;">{html.escape(empty_message)}'
                f'</div>{near_html}')

    passed = candidates if passed_filters is None else passed_filters
    progress = f"{passed} passed filters · {candidates} available for review"
    if screened is not None:
        progress += f" · {screened} scored this run"

    stats_safe = stats if isinstance(stats, dict) else {}

    html_doc = f"""<!doctype html><html><body style="margin:0;padding:20px;background:{BG};
font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
<div style="max-width:640px;margin:0 auto;">
  <div style="color:{TEXT};font-size:22px;font-weight:800;">Your job digest</div>
  <div style="color:{MUTED};font-size:13px;margin:6px 0 20px 0;">
    {today} · scanned {scanned} postings · {progress} ·
    {len(jobs)} made the cut<br>
    tracker before this run: {stats_safe.get('tracked', 0)} reviewed · {stats_safe.get('applied', 0)} applied
    {source_lines_html}
    {drops_html}
  </div>
  {body}
  <div style="color:{MUTED};font-size:11px;line-height:1.6;margin-top:18px;
       border-top:1px solid {LINE};padding-top:14px;">
    Drafts are starting points, not send-ready. Read the JD, edit the note,
    then submit it yourself.
  </div>
</div></body></html>"""
    return subject, html_doc


_BOARD_PERMANENT_GONE_RE = re.compile(
    r"^([a-z0-9_-]+)/([^/\s]+)\s*->\s*(?:HTTP\s+(?:404|410)\b|non-JSON response\b)",
    re.IGNORECASE,
)
_DETAIL_PERMANENT_GONE_RE = re.compile(
    r"^([a-z0-9_-]+)/[^\s]+\s+details\s*->\s*HTTP\s+(?:404|410)\b",
    re.IGNORECASE,
)


def is_permanent_board_warning(warning: Any) -> bool:
    return isinstance(warning, str) and bool(_BOARD_PERMANENT_GONE_RE.match(warning.strip()))


def has_http_failure(source_counts: dict | None) -> bool:
    warnings = _normalize_warnings(source_counts)
    if not warnings:
        return False
    ats_boards = source_counts.get("ats_boards") if isinstance(source_counts, dict) else None
    has_live_ats = isinstance(ats_boards, int) and not isinstance(ats_boards, bool) and ats_boards > 0
    ats_health = source_counts.get("ats_health") if isinstance(source_counts, dict) else None
    by_ats = ats_health.get("by_ats") if isinstance(ats_health, dict) else None

    gone_by_ats: dict[str, int] = {}
    for warning in warnings:
        m_detail = _DETAIL_PERMANENT_GONE_RE.match(warning)
        if m_detail and has_live_ats:
            provider = m_detail.group(1).lower()
            if isinstance(by_ats, dict) and isinstance(by_ats.get(provider), dict):
                if by_ats[provider].get("jobs", 0) <= 0:
                    return True
            continue

        m_board = _BOARD_PERMANENT_GONE_RE.match(warning)
        if m_board and has_live_ats:
            provider = m_board.group(1).lower()
            if isinstance(ats_health, dict) and isinstance(by_ats, dict) and isinstance(by_ats.get(provider), dict):
                prov = by_ats[provider]
                overall_cfg = ats_health.get("configured", 0)
                overall_fail = ats_health.get("failed", 0)
                if prov.get("succeeded", 0) <= 0 or overall_cfg <= 0 or overall_fail * 2 >= overall_cfg:
                    return True
                continue
            gone_by_ats[provider] = gone_by_ats.get(provider, 0) + 1
            if gone_by_ats[provider] >= 3:
                return True
            continue

        if (
            re.search(r"\bHTTP\s+\d{3}\b", warning, re.IGNORECASE)
            or re.search(
                r"\b(?:quota exceeded|all sources down|invalid response envelope|non-JSON response)\b",
                warning,
                re.IGNORECASE,
            )
            or re.search(
                r"->\s*(?:[A-Za-z][A-Za-z0-9]*)?(?:Error|Exception|Timeout|Disconnected)\b",
                warning,
            )
        ):
            return True
    return False


def write(html_doc: str, path: str | Path = "out/digest.html") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html_doc, encoding="utf-8")
    return path
