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
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode, Node, SequenceNode

from . import digest as digest_mod
from . import llm, mailer
from . import ui as ui_mod
from .fetch import (
    enabled_ats,
    fetch_all,
    fetch_configured,
    hydrate_missing_descriptions,
    probe_company_boards,
    summarize_ats_health,
)
from .mock import fetch_all_mock
from .matching import prioritize
from .prefilter import dedupe_jobs, prefilter
from .providers import LLMError, resolve
from .store import Store, StoreError

ROOT = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    """Invalid or ambiguous YAML configuration."""


class _UniqueKeyLoader(yaml.SafeLoader):
    def __init__(self, stream: Any) -> None:
        super().__init__(stream)
        self._explicit_key_nodes_by_mapping: dict[int, set[int]] = {}

    def construct_document(self, node: Node) -> Any:
        _remember_explicit_key_nodes(self, node)
        return super().construct_document(node)


def _remember_explicit_key_nodes(loader: _UniqueKeyLoader, node: Node) -> None:
    tracked = loader._explicit_key_nodes_by_mapping

    def remember(current: Node) -> None:
        if isinstance(current, MappingNode):
            marker = id(current)
            if marker in tracked:
                return
            tracked[marker] = {
                id(key_node)
                for key_node, _ in current.value
                if key_node.tag != "tag:yaml.org,2002:merge"
            }
            for key_node, value_node in current.value:
                remember(key_node)
                remember(value_node)
        elif isinstance(current, SequenceNode):
            for child in current.value:
                remember(child)

    remember(node)


def _construct_unique_mapping(
    loader: _UniqueKeyLoader,
    node: MappingNode,
    deep: bool = False,
) -> dict:
    explicit_key_nodes = loader._explicit_key_nodes_by_mapping[id(node)]
    loader.flatten_mapping(node)
    mapping = {}
    explicit_keys = set()
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            hash(key)
        except TypeError as e:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "found an unhashable key",
                key_node.start_mark,
            ) from e
        is_explicit = id(key_node) in explicit_key_nodes
        if is_explicit:
            if key in explicit_keys:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r}",
                    key_node.start_mark,
                )
            explicit_keys.add(key)
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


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


def _cfg(path: str | Path) -> Any:
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"config not found: {p}  (run from the project root)")
    try:
        data = yaml.load(
            p.read_text(encoding="utf-8-sig"),
            Loader=_UniqueKeyLoader,
        )
    except yaml.YAMLError as e:
        raise ConfigError(f"{p}: {e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"{p} must contain a mapping at the root")
    return data


def _load_companies(path: str | Path, *, optional: bool) -> list[dict] | None:
    try:
        data = _cfg(path)
    except (SystemExit, ConfigError, OSError, UnicodeError, yaml.YAMLError) as e:
        if not optional:
            raise
        print(f"  ! {path} could not be read ({e}); continuing without board names")
        return []
    failure = "continuing without board names" if optional else "cannot fetch configured ATS sources"
    if not isinstance(data, dict):
        print(f"  ! {path} must contain a mapping; {failure}")
        return [] if optional else None
    companies = data.get("companies", [])
    if not isinstance(companies, list):
        print(f"  ! {path} companies field must be a list; {failure}")
        return [] if optional else None
    return [company for company in companies if isinstance(company, dict)]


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
    if getattr(args, "internship", False):
        # The flag promises an internship-only search; the overlay above may
        # explicitly set it to false, so enforce it after the merge.
        filters["internship_only"] = True

    # ---- 1. fetch
    print("\n[1/5] fetching boards")
    companies_file = cfg.get("companies_file") or "companies.yaml"
    companies: list[dict] = []
    if args.mock:
        jobs = fetch_all_mock()
        source_counts: dict[str, Any] = {"mock": len(jobs)}
        if Path(companies_file).exists():
            companies = _load_companies(companies_file, optional=True)
    else:
        sources_cfg = cfg.get("sources")
        # The fetch layer reads filters.max_age_days (e.g. for JSearch's
        # date_posted). Pass the effective filters so --internship overlays
        # reach the provider, not just the local prefilter.
        fetch_cfg = {**cfg, "filters": filters}
        if isinstance(sources_cfg, dict) and sources_cfg:
            allowed_ats = enabled_ats(sources_cfg)
            ats_enabled = bool(allowed_ats)
            if ats_enabled or Path(companies_file).exists():
                loaded_companies = _load_companies(companies_file, optional=not ats_enabled)
                if loaded_companies is None:
                    return 1
                companies = loaded_companies
                usable_boards = [
                    company for company in companies
                    if isinstance(company.get("ats"), str)
                    and company["ats"] in allowed_ats
                    and isinstance(company.get("slug"), str)
                    and company["slug"].strip()
                ]
                if ats_enabled and not usable_boards:
                    print("companies.yaml has no valid ATS entries")
                    return 1
            jobs, source_counts = fetch_configured(fetch_cfg, companies)
        else:
            loaded_companies = _load_companies(companies_file, optional=False)
            if loaded_companies is None:
                return 1
            companies = loaded_companies
            if not companies:
                print("companies.yaml has no entries")
                return 1
            warnings: list[str] = []
            jobs = fetch_all(companies, warnings=warnings)
            source_counts = {
                "ats_boards": len(jobs),
                "ats_health": summarize_ats_health(companies, warnings, jobs),
                "warnings": warnings,
            }

    source_failure = digest_mod.has_http_failure(source_counts)
    raw_warnings = source_counts.get("warnings") or [] if isinstance(source_counts, dict) else []
    if isinstance(raw_warnings, str):
        raw_warnings = [raw_warnings]
    stale_board_warnings: list[str] = []
    if isinstance(raw_warnings, (list, tuple, set, frozenset)):
        for w in raw_warnings:
            if isinstance(w, str) and w.strip():
                text = w.strip()
                print(f"  ! {text}")
                if not source_failure and digest_mod.is_permanent_board_warning(text):
                    stale_board_warnings.append(text)
    if stale_board_warnings:
        print("  hint: run python -m jobhunt check-boards to check if any stale board moved ATS")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            for w in stale_board_warnings:
                print(f"::warning::{w}")

    scanned = len(jobs)
    if not scanned:
        print("no postings fetched from any source")

    rec_entries: list[Any] = []
    for raw_recognized in (cfg.get("recognized_companies"), filters.get("recognized_companies")):
        if isinstance(raw_recognized, str):
            rec_entries.append(raw_recognized)
        elif isinstance(raw_recognized, (list, tuple, set, frozenset)):
            rec_entries.extend(raw_recognized)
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
    prefilter_drops: dict[str, int] = {}
    jobs = prefilter(jobs, filters, stats_out=prefilter_drops)
    passed_filters = len(jobs)
    jobs = dedupe_jobs(jobs, dedupe_seen)
    deduped_drops = passed_filters - len(jobs)
    after_dedupe = len(jobs)
    print(f"  eligible + deduped: {scanned} -> {len(jobs)}")
    if refresh:
        jobs = [j for j in jobs if not store.data.get(j.job_id, {}).get("applied")
                and not store.data.get(j.job_id, {}).get("emailed")]
        print(f"  refresh: {len(jobs)} available (applied/emailed jobs excluded)")
    else:
        jobs = store.unseen(jobs)
        print(f"  new since last run: {len(jobs)}")
    already_seen_drops = after_dedupe - len(jobs)
    jobs = prioritize(jobs, profile)
    candidates = len(jobs)
    if args.limit is not None:
        if args.limit <= 0:
            print("--limit must be greater than 0")
            return 1
        jobs = jobs[:args.limit]
        print(f"  --limit {args.limit} applied")
    limited_drops = candidates - len(jobs)

    drop_counts: dict[str, int] = {
        **prefilter_drops,
        "deduped": deduped_drops,
        "already_seen": already_seen_drops,
        "limited": limited_drops,
    }

    if not jobs:
        subject, doc = digest_mod.build([], scanned, 0, store.stats(),
                                       screened=0, passed_filters=passed_filters,
                                       source_counts=source_counts,
                                       drop_counts=drop_counts)
        path = digest_mod.write(doc, cfg.get("digest_file", "out/digest.html"))
        message = "search incomplete due to source failures" if source_failure else "nothing new today"
        print(f"\n{message}. preview: {path}")
        sent = _deliver(args, subject, doc)
        return 1 if source_failure or (args.send and not sent) else 0

    # ---- 3. screen
    if not args.mock:
        hydrate_warnings: list[str] = []
        hydrate_missing_descriptions(jobs, warnings=hydrate_warnings)
        if hydrate_warnings and isinstance(source_counts, dict):
            existing_warnings = source_counts.setdefault("warnings", [])
            if isinstance(existing_warnings, list):
                existing_warnings.extend(hydrate_warnings)
            source_failure = source_failure or digest_mod.has_http_failure(source_counts)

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

    screening_failures = sum(j.score is None for j in jobs)
    if screening_failures:
        print(f"\n! screening incomplete: {screening_failures} posting(s) could not be scored; "
              "they remain eligible for retry.")

    threshold = float(cfg.get("score_threshold", 7.0))
    top_n = int(cfg.get("max_per_digest", 5))
    near_miss_min = float(cfg.get("near_miss_threshold", 5.0))
    near_miss_cap = max(0, int(cfg.get("max_near_misses", 10)))
    above = sorted([j for j in jobs if j.score is not None and j.score >= threshold],
                   key=lambda j: j.score or 0, reverse=True)
    shortlist = above[:top_n]
    overflow = max(0, len(above) - len(shortlist))
    if near_miss_min < threshold and near_miss_cap > 0:
        near_miss_all = sorted(
            [j for j in jobs if j.score is not None and near_miss_min <= j.score < threshold],
            key=lambda j: j.score or 0, reverse=True,
        )
        near_misses = near_miss_all[:near_miss_cap]
        hard_rejected = [j for j in jobs if j.score is not None and j.score < near_miss_min]
    else:
        near_miss_all = []
        near_misses = []
        hard_rejected = [j for j in jobs if j.score is not None and j.score < threshold]
    drop_counts.update({
        "screening_failed": screening_failures,
        "below_cutoff": len(hard_rejected),
        "near_misses": len(near_miss_all),
        "overflow": overflow,
    })
    print(f"  {len(shortlist)} scored >= {threshold} ({len(near_misses)} near misses)")

    # ---- 4. draft
    draft_failed = 0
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
        draft_failed = pending
        if pending:
            print(f"  ! {pending} kit(s) failed; those matches remain eligible for the next run")
        if not ready:
            store.record(hard_rejected, emailed=False)
            store.export_csv(cfg.get("tracker_csv", "out/tracker.csv"))
            print("\nDrafting produced no kits. Retry the run; no digest was updated or emailed.")
            return 1
        shortlist = ready
    drop_counts["draft_failed"] = draft_failed

    # ---- 5. digest
    print("\n[5/5] digest")
    subject, doc = digest_mod.build(shortlist, scanned, candidates, store.stats(),
                                   screened=sum(j.score is not None for j in jobs),
                                   passed_filters=passed_filters,
                                   source_counts=source_counts,
                                   screening_failures=screening_failures,
                                   drop_counts=drop_counts,
                                   near_misses=near_misses)
    path = digest_mod.write(doc, cfg.get("digest_file", "out/digest.html"))
    print(f"  wrote {path}")

    sent = _deliver(args, subject, doc)

    # Hard rejections are finished. Never record shortlisted or near-miss jobs
    # unless --send actually delivered the digest.
    store.record(hard_rejected, emailed=False)
    if args.send and sent:
        store.record(near_misses, emailed=False)
        store.record(shortlist, emailed=True)
    csv_path = store.export_csv(cfg.get("tracker_csv", "out/tracker.csv"))

    print(f"\nfunnel: {scanned} scanned -> {passed_filters} passed filters "
          f"-> {candidates} new -> {len(shortlist)} in digest ({len(near_misses)} near misses)")
    print(f"subject: {subject}")
    print(f"tracker: {store.stats()}  ({csv_path})")
    return 1 if source_failure or screening_failures or (args.send and not sent) else 0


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


def cmd_ui(args) -> int:
    """Start the local FastAPI backend and Vite frontend together."""
    return ui_mod.launch_ui(
        ROOT,
        host=args.host,
        api_port=args.api_port,
        ui_port=args.port,
        reload=not args.no_reload,
        open_browser=args.open,
    )


def cmd_check_boards(args) -> int:
    """Audit companies.yaml boards and probe alternate ATS endpoints for broken/empty slugs."""
    cfg = _cfg(args.config)
    companies_file = cfg.get("companies_file") or "companies.yaml"
    companies = _load_companies(companies_file, optional=False)
    if companies is None:
        return 1
    results = probe_company_boards(companies, discover=not args.no_discover)
    broken = [r for r in results if r["warnings"]]
    empty = [r for r in results if not r["warnings"] and r["jobs"] == 0]
    healthy = len(results) - len(broken) - len(empty)
    print(f"checked {len(results)} boards: {healthy} healthy, {len(broken)} failed, {len(empty)} empty")

    for r in broken:
        msg = ", ".join(r["warnings"])
        print(f"  ! {r['name']} ({r['ats']}/{r['slug']}): {msg}")
        for s in r["suggestions"]:
            print(f"    -> try {{ats: {s['ats']}, slug: {s['slug']}, name: {r['name']}}} ({s['jobs']} jobs)")
    if args.include_zero:
        for r in empty:
            print(f"  - {r['name']} ({r['ats']}/{r['slug']}): 0 jobs")
            for s in r["suggestions"]:
                print(f"    -> try {{ats: {s['ats']}, slug: {s['slug']}, name: {r['name']}}} ({s['jobs']} jobs)")

    if args.strict and (broken or (args.include_zero and empty)):
        return 1
    return 0


def main(argv=None) -> int:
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

    sc = sub.add_parser("check-boards", help="audit companies.yaml and probe moved ATS boards")
    sc.add_argument("--no-discover", action="store_true", help="skip probing other ATS providers on failures")
    sc.add_argument("--include-zero", action="store_true", help="also report HTTP 200 boards returning 0 jobs")
    sc.add_argument("--strict", action="store_true", help="exit 1 if any checked board failed")
    sc.set_defaults(func=cmd_check_boards)

    su = sub.add_parser("ui", help="start the local API and React dashboard together")
    su.add_argument("--host", choices=["127.0.0.1", "localhost"], default="127.0.0.1",
                    help="local bind address (default: 127.0.0.1)")
    su.add_argument("--port", type=ui_mod.valid_port, default=5173,
                    help="frontend Vite port (default: 5173)")
    su.add_argument("--api-port", type=ui_mod.valid_port, default=8000,
                    help="FastAPI backend port (default: 8000)")
    su.add_argument("--no-reload", action="store_true",
                    help="disable uvicorn auto-reload")
    su.add_argument("--open", action="store_true",
                    help="open the dashboard in your default browser once ready")
    su.set_defaults(func=cmd_ui)

    args = p.parse_args(argv)
    if args.cmd != "ui":
        _load_env()
    try:
        return args.func(args)
    except ConfigError as e:
        print(f"configuration error: {e}")
        return 1
    except StoreError as e:
        print(f"tracker error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
