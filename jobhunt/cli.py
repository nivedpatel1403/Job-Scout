"""jobhunt CLI: profile -> fetch -> prefilter -> screen -> draft -> digest -> mail.

The agent never submits an application. It finds, filters, ranks and drafts.
A human reads the digest, edits the note, and presses submit.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import yaml

from . import digest as digest_mod
from . import llm, mailer
from .fetch import fetch_all, fetch_configured
from .mock import fetch_all_mock
from .matching import prioritize
from .prefilter import dedupe_jobs, prefilter
from .providers import LLMError, resolve
from .store import Store, StoreError

ROOT = Path(__file__).resolve().parent.parent


def _load_env(path: str = ".env") -> None:
    """Minimal .env reader so there is no python-dotenv dependency."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _cfg(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"config not found: {p}  (run from the project root)")
    return yaml.safe_load(p.read_text(encoding="utf-8-sig")) or {}


def _deliver(args, subject: str, doc: str) -> bool:
    """Mail the digest when --send was passed. Never raises: a delivery
    problem is reported and the digest is left on disk."""
    if not args.send:
        print("  --send not passed, email skipped")
        return False
    try:
        mailer.send(subject, doc)
        return True
    except Exception as e:  # bad app password, blocked port, offline
        print(f"  ! email failed ({type(e).__name__}: {e}) — digest still on disk")
        return False


def _positive_int(value: str) -> int:
    try:
        val = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid integer: {value!r}")
    if val <= 0:
        raise argparse.ArgumentTypeError(f"--limit must be greater than 0, got {val}")
    return val


def validate_profile(profile: Any) -> dict:
    if not isinstance(profile, dict):
        raise ValueError("profile must be a JSON object")
    if not profile:
        raise ValueError("profile cannot be empty")
    if "core_skills" in profile:
        if not isinstance(profile["core_skills"], list) or not all(isinstance(s, str) for s in profile["core_skills"]):
            raise ValueError("profile 'core_skills' must be a list of strings")
    if "years_experience" in profile:
        if not isinstance(profile["years_experience"], (int, float)) or profile["years_experience"] < 0:
            raise ValueError("profile 'years_experience' must be a non-negative number")
    if "target_titles" in profile:
        if not isinstance(profile["target_titles"], list) or not all(isinstance(t, str) for t in profile["target_titles"]):
            raise ValueError("profile 'target_titles' must be a list of strings")
    if "domains" in profile:
        if not isinstance(profile["domains"], list) or not all(isinstance(d, str) for d in profile["domains"]):
            raise ValueError("profile 'domains' must be a list of strings")
    if "notable_projects" in profile:
        if not isinstance(profile["notable_projects"], list) or not all(isinstance(p, str) for p in profile["notable_projects"]):
            raise ValueError("profile 'notable_projects' must be a list of strings")
    if "seniority" in profile and not isinstance(profile["seniority"], str):
        raise ValueError("profile 'seniority' must be a string")
    if "education" in profile and not isinstance(profile["education"], str):
        raise ValueError("profile 'education' must be a string")
    return profile


def _load_profile(cfg: dict, allow_sample: bool) -> dict | None:
    path = Path(cfg.get("profile_file", "profile.json"))
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return validate_profile(data)
        except (json.JSONDecodeError, ValueError) as e:
            print(f"invalid {path}: {e}")
            return None

    sample = ROOT / "profile.example.json"
    if allow_sample and sample.exists():
        print(f"  ! {path} missing — using {sample.name} for this dry run.")
        print("    Build the real one: python -m jobhunt profile --resume resume.pdf")
        try:
            data = json.loads(sample.read_text(encoding="utf-8-sig"))
            return validate_profile(data)
        except (json.JSONDecodeError, ValueError) as e:
            print(f"invalid sample profile in {sample}: {e}")
            return None

    print(f"missing {path} — run `python -m jobhunt profile --resume <file>` first")
    return None


# ------------------------------------------------------------------ profile --
def cmd_profile(args) -> int:
    src = Path(args.resume)
    if not src.exists():
        print(f"resume not found: {src}")
        return 1
    is_pdf = src.suffix.lower() == ".pdf"

    try:
        provider, model = resolve("draft")
        print(f"reading {src.name} via {provider.name}/{model} ...")
        profile = llm.build_profile(
            resume_bytes=src.read_bytes() if is_pdf else None,
            resume_text=None if is_pdf else src.read_text(encoding="utf-8", errors="replace"),
            is_pdf=is_pdf, provider=provider, model=model,
        )
        validate_profile(profile)
    except (LLMError, ValueError) as e:
        print(f"profile extraction failed: {e}")
        return 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(profile, indent=2, ensure_ascii=False),
                        encoding="utf-8")
    print(f"wrote {args.out}\n")
    print(json.dumps(profile, indent=2, ensure_ascii=False)[:900])
    return 0


# ---------------------------------------------------------------------- run --
def cmd_run(args) -> int:
    cfg = _cfg(args.config)
    profile = _load_profile(cfg, allow_sample=args.mock)
    if profile is None:
        return 1
    store = Store(cfg.get("seen_file", "seen.json"))
    raw_filters = cfg.get("filters")
    filters = dict(raw_filters) if isinstance(raw_filters, dict) else {}
    if getattr(args, "internship", False) or (profile.get("seniority") or "").lower() == "intern":
        intern_cfg = cfg.get("internship_filters")
        if isinstance(intern_cfg, dict):
            filters = {**filters, **intern_cfg}

    # ---- 1. fetch
    print("\n[1/5] fetching boards")
    companies_file = cfg.get("companies_file") or "companies.yaml"
    companies: list[dict] = []
    if args.mock:
        jobs = fetch_all_mock()
        source_counts: dict[str, Any] = {"mock": len(jobs)}
        if Path(companies_file).exists():
            companies = _cfg(companies_file).get("companies") or []
    else:
        sources_cfg = cfg.get("sources")
        if isinstance(sources_cfg, dict) and sources_cfg:
            if bool(sources_cfg.get("use_companies_file", True)) or Path(companies_file).exists():
                companies = _cfg(companies_file).get("companies") or []
            jobs, source_counts = fetch_configured(cfg, companies)
        else:
            companies = _cfg(companies_file).get("companies") or []
            if not companies:
                print("companies.yaml has no entries")
                return 1
            jobs = fetch_all(companies)
            source_counts = {"ats_boards": len(jobs)}

    raw_warnings = source_counts.get("warnings") or [] if isinstance(source_counts, dict) else []
    if isinstance(raw_warnings, str):
        raw_warnings = [raw_warnings]
    if isinstance(raw_warnings, (list, tuple, set, frozenset)):
        for w in raw_warnings:
            if isinstance(w, str) and w.strip():
                print(f"  ! {w.strip()}")

    scanned = len(jobs)
    if not scanned:
        print("no postings fetched from any source")

    raw_recognized = cfg.get("recognized_companies")
    if isinstance(raw_recognized, str):
        rec_entries: list[Any] = [raw_recognized]
    elif isinstance(raw_recognized, (list, tuple, set, frozenset)):
        rec_entries = list(raw_recognized)
    else:
        rec_entries = []
    company_names = [
        c["name"] for c in companies
        if isinstance(c, dict) and isinstance(c.get("name"), str)
    ]
    recognized: list[str] = []
    seen_rec: set[str] = set()
    for entry in rec_entries + company_names:
        if not isinstance(entry, str):
            continue
        cleaned = entry.strip()
        if not cleaned:
            continue
        key = " ".join(cleaned.lower().split())
        if key not in seen_rec:
            seen_rec.add(key)
            recognized.append(cleaned)
    if recognized:
        filters["recognized_companies"] = recognized

    # ---- 2. dedupe + prefilter (deterministic, free, no LLM)
    print("\n[2/5] filtering")
    refresh = bool(getattr(args, "refresh", False))
    if refresh:
        dedupe_seen = {
            k: v for k, v in store.data.items()
            if isinstance(v, dict) and (v.get("applied") or v.get("emailed"))
        }
    else:
        dedupe_seen = store.data
    jobs = dedupe_jobs(jobs, dedupe_seen)
    print(f"  dedupe: {scanned} -> {len(jobs)}")
    jobs = prefilter(jobs, filters)
    passed_filters = len(jobs)
    if refresh:
        jobs = [j for j in jobs if not store.data.get(j.job_id, {}).get("applied")
                and not store.data.get(j.job_id, {}).get("emailed")]
        print(f"  refresh: {len(jobs)} available (applied/emailed jobs excluded)")
    else:
        jobs = store.unseen(jobs)
        print(f"  new since last run: {len(jobs)}")
    jobs = prioritize(jobs, profile)
    candidates = len(jobs)
    if args.limit is not None:
        if args.limit <= 0:
            print("--limit must be greater than 0")
            return 1
        jobs = jobs[:args.limit]
        print(f"  --limit {args.limit} applied")

    if not jobs:
        subject, doc = digest_mod.build([], scanned, 0, store.stats(),
                                       screened=0, passed_filters=passed_filters,
                                       source_counts=source_counts)
        path = digest_mod.write(doc, cfg.get("digest_file", "out/digest.html"))
        print(f"\nnothing new today. preview: {path}")
        sent = _deliver(args, subject, doc)
        return 1 if args.send and not sent else 0

    # ---- 3. screen
    scorer = "keyword" if args.scorer == "keyword" else "llm"
    if scorer == "keyword":
        print(f"\n[3/5] screening {len(jobs)} jobs (keyword stub — DEV ONLY)")
        llm.keyword_screen(jobs, profile)
    else:
        try:
            provider, model = resolve("screen")
        except LLMError as e:
            print(f"\n{e}\nNo key? Run with --scorer keyword for an offline dry run.")
            return 1
        print(f"\n[3/5] screening {len(jobs)} jobs via {provider.name}/{model}")
        llm.screen(jobs, profile,
                   batch_size=int(cfg.get("screen_batch_size", 8)),
                   jd_chars=int(cfg.get("screen_jd_chars", 1400)),
                   provider=provider, model=model,
                   require_evidence=bool(cfg.get("screen_require_evidence", False)))

    # If every batch failed, the digest would be empty and — worse — we would
    # record these jobs as seen and never show them again. Bail instead.
    if scorer == "llm" and not any(j.score is not None for j in jobs):
        print("\n! screening produced no usable scores (see the warnings above).\n"
              "  Not recording these jobs, so the next run retries them.\n"
              "  Causes: bad key, rate limit, wrong model id, or a posting whose\n"
              "  evidence the validator rejected — the warning names the job.")
        return 1

    threshold = float(cfg.get("score_threshold", 7.0))
    top_n = int(cfg.get("max_per_digest", 5))
    shortlist = sorted([j for j in jobs if j.score is not None and j.score >= threshold],
                       key=lambda j: j.score or 0, reverse=True)[:top_n]
    rejected = [j for j in jobs if j.score is not None and j.score < threshold]
    print(f"  {len(shortlist)} scored >= {threshold}")

    # ---- 4. draft
    print(f"\n[4/5] drafting kits for {len(shortlist)}")
    if not shortlist:
        print("  nothing cleared the threshold")
    elif scorer == "keyword" or args.no_draft:
        print("  skipped (keyword scorer / --no-draft)")
    else:
        try:
            provider, model = resolve("draft")
            print(f"  via {provider.name}/{model}")
            llm.draft(shortlist, profile,
                      jd_chars=int(cfg.get("draft_jd_chars", 6000)),
                      provider=provider, model=model)
        except LLMError as e:
            print(f"  ! drafting unavailable: {e}")
        ready = [j for j in shortlist if any(j.draft.values())]
        pending = len(shortlist) - len(ready)
        if pending:
            print(f"  ! {pending} kit(s) failed; those matches remain eligible for the next run")
        if not ready:
            store.record(rejected, emailed=False)
            store.export_csv(cfg.get("tracker_csv", "out/tracker.csv"))
            print("\nDrafting produced no kits. Retry the run; no digest was updated or emailed.")
            return 1
        shortlist = ready

    # ---- 5. digest
    print("\n[5/5] digest")
    subject, doc = digest_mod.build(shortlist, scanned, candidates, store.stats(),
                                   screened=sum(j.score is not None for j in jobs),
                                   passed_filters=passed_filters,
                                   source_counts=source_counts)
    path = digest_mod.write(doc, cfg.get("digest_file", "out/digest.html"))
    print(f"  wrote {path}")

    sent = _deliver(args, subject, doc)

    # Rejections are finished; failed screening and overflow matches must retry.
    store.record(rejected, emailed=False)
    # A preview counts as shown. Failed delivery does not consume the shortlist.
    if not args.send or sent:
        store.record(shortlist, emailed=sent)
    csv_path = store.export_csv(cfg.get("tracker_csv", "out/tracker.csv"))

    print(f"\nfunnel: {scanned} scanned -> {passed_filters} passed filters "
          f"-> {candidates} new -> {len(shortlist)} in digest")
    print(f"subject: {subject}")
    print(f"tracker: {store.stats()}  ({csv_path})")
    return 1 if args.send and not sent else 0


# ------------------------------------------------------------------- misc --
def cmd_applied(args) -> int:
    store = Store(_cfg(args.config).get("seen_file", "seen.json"))
    ok = store.mark_applied(args.job_id)
    print("marked applied" if ok else f"unknown job_id: {args.job_id}")
    return 0 if ok else 1


def cmd_stats(args) -> int:
    cfg = _cfg(args.config)
    store = Store(cfg.get("seen_file", "seen.json"))
    print(json.dumps(store.stats(), indent=2))
    print(f"csv: {store.export_csv(cfg.get('tracker_csv', 'out/tracker.csv'))}")
    return 0


def main(argv=None) -> int:
    _load_env()
    p = argparse.ArgumentParser(
        prog="jobhunt",
        description="Personal job-search agent. Finds and drafts; never submits.")
    p.add_argument("--config", default="config.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("profile", help="turn a resume into profile.json")
    sp.add_argument("--resume", required=True, help="path to a .pdf, .txt or .md resume")
    sp.add_argument("--out", default="profile.json")
    sp.set_defaults(func=cmd_profile)

    sr = sub.add_parser("run", help="run the daily pipeline")
    sr.add_argument("--mock", action="store_true", help="bundled fixtures, no network")
    sr.add_argument("--scorer", choices=["llm", "keyword", "claude"], default="llm",
                    help="keyword = offline stub, needs no API key ('claude' is an "
                         "alias for 'llm', kept for older docs)")
    sr.add_argument("--no-draft", action="store_true", help="skip the expensive stage")
    sr.add_argument("--refresh", action="store_true",
                    help="reconsider previously reviewed jobs; keep applied/emailed jobs excluded")
    sr.add_argument("--send", action="store_true", help="actually email the digest")
    sr.add_argument("--internship", action="store_true", help="restrict search to internships matching profile criteria")
    sr.add_argument("--limit", type=_positive_int, help="cap jobs sent to the LLM (cost guard)")
    sr.set_defaults(func=cmd_run)

    sa = sub.add_parser("applied", help="mark a job_id as applied")
    sa.add_argument("job_id")
    sa.set_defaults(func=cmd_applied)

    ss = sub.add_parser("stats", help="tracker summary + CSV export")
    ss.set_defaults(func=cmd_stats)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except StoreError as e:
        print(f"tracker error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
