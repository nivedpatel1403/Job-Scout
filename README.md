# jobhunt — Personal Job-Search & Application-Kit Agent

**jobhunt** automates daily job discovery without removing human judgment. Conventional scrapers either violate platform terms or dump hundreds of noisy listings into your inbox. `jobhunt` pulls directly from public ATS APIs and no-key job feeds, runs a deterministic zero-token filter and pay/company gate, deduplicates across sources, scores surviving roles against your profile with quoted requirement evidence, drafts tailored application kits for top matches, and emails an inline-CSS HTML digest.

**It never submits an application.** It finds, filters, ranks, and drafts. You read the digest, edit the cover note, and press submit yourself.

> **New to Python?** Read **[SETUP.md](SETUP.md)** instead — a step-by-step guide that assumes nothing is installed.

---

## Architecture Overview

```
     +-------------------------------------------------------------------+
     |              PUBLIC ATS BOARDS (6) & NO-KEY FEEDS (3)             |
     |  Greenhouse · Lever · Ashby · Workable · SmartRecruiters · Recruitee |
     |                  Remotive · Himalayas · Arbeitnow                 |
     +---------------------------------+---------------------------------+
                                       | JSON Payloads (Retry + Envelope Check)
                                       v
+-----------------------------------------------------------------------------+
|                           JOBHUNT DAILY PIPELINE                            |
|                                                                             |
|  +----------------------+   +----------------------+   +-----------------+  |
|  | 1. INGESTION         |-->| 2. PREFILTER & PAY   |-->| 3. DEDUPE &     |  |
|  | (jobhunt/fetch.py)   |   | (jobhunt/prefilter.py|   |    PRIORITIZE   |  |
|  | Parallel board fetch |   | Title, city/remote,  |   | (prefilter.py + |  |
|  | & pure ATS parsers   |   | timezone, age, INR   |   |  matching.py)   |  |
|  |                      |   | pay & company gate   |   | 3-tier dedupe + |  |
|  +----------------------+   +----------------------+   | company turns   |  |
|                                                        +--------+--------+  |
|                                                                 |           |
|  +--------------------------------------------------------------v--------+  |
|  |             4. EVIDENCE SCREENING & KIT DRAFTING                      |  |
|  |     (jobhunt/llm.py + requirements.py via jobhunt/providers.py)       |  |
|  |   Batched JD screening with quoted evidence + per-job kit drafting    |  |
|  +------------------------+----------------------------+-----------------+  |
|                           |                            |                    |
|                           v                            v                    |
|  +-----------------------------+      +----------------------------------+  |
|  | 5. TRACKER & STORE          |      | 6. HTML DIGEST & DELIVERY        |  |
|  | (jobhunt/store.py)          |      | (jobhunt/digest.py + mailer.py)  |  |
|  | File-locked atomic          |      | Inline-CSS dark HTML digest,     |  |
|  | seen.json + out/tracker.csv |      | Quick scan, pills & STARTTLS     |  |
|  +-----------------------------+      +----------------------------------+  |
+-----------------------------------------------------------------------------+
```

---

## Features

1. **Multi-Source Ingestion (`jobhunt/fetch.py`)**: Polls **6 public ATS APIs** (`greenhouse`, `lever`, `ashby`, `workable`, `smartrecruiters`, `recruitee`) and **3 no-key job feeds** (`remotive`, `himalayas`, `arbeitnow`). Uses `ThreadPoolExecutor(max_workers=10)`, 3-attempt retries with exponential backoff (`1s`, `2s`) on connection/timeout/5xx failures, JSON envelope validation, SmartRecruiters pagination + detail hydration (up to 5 pages / 50 postings), and pure `parse_*` functions kept separate from HTTP. `companies.yaml` ships with **145** boards (`88` Greenhouse, `36` Ashby, `13` Lever, `7` SmartRecruiters, `1` Recruitee).
2. **Deterministic Prefiltering & Compensation Gate (`jobhunt/prefilter.py`)**: Filters before any LLM token is spent — title `include_titles`/`exclude_titles` regexes, `internship_only` checks, location & remote restrictions (including Himalayas `locationRestrictions` and `UTC+5:30` / `Asia/Kolkata` timezone offsets), `max_age_days` (`90` in `config.yaml`), INR stipend/annual salary parsing (`min_stipend: 20000`, `min_annual: 350000`, masking PPO/future conversion pay and foreign currencies), `allow_unstated_locations` (`bangalore`, `bengaluru`), and a `recognized_companies` gate (merging `config.yaml`'s 35 companies with all employers in `companies.yaml`).
3. **Three-Tier Cross-Source Deduplication (`jobhunt/prefilter.py`)**: Eliminates duplicate listings across boards and feeds by (1) exact `job_id`, (2) normalized URL (`https`, stripping `www.`, default ports, trailing `/`, `utm_*` and tracking query params while preserving SPA `#/...` routes), and (3) normalized `(company, title, location)` across distinct sources (normalizing legal suffixes and Indian city aliases such as `bengaluru` ↔ `bangalore`).
4. **Target-Role Prioritization (`jobhunt/matching.py`)**: Orders surviving candidates before `--limit` slicing — grouping by career-level band when `seniority` is `"intern"`, ranking by `target_titles` word overlap, and interleaving one posting per company in round-robin turns so a single employer cannot exhaust a limited run.
5. **Evidence-Validated Screening & Kit Drafting (`jobhunt/llm.py`, `jobhunt/requirements.py`, `jobhunt/providers.py`)**:
   - `extract_requirements()` extracts up to 10 requirement lines per JD (`screen_jd_chars: 12000`, `screen_batch_size: 3`).
   - `screen()` evaluates every requirement against indexed `CANDIDATE FACTS` from `profile.json`, prevents `years_experience` from satisfying degree requirements, downgrades unverified specialized terms (`OWASP`, `VAPT`, `CTF`, `bug bounty`, `LLM`, `tier-1`) to `unknown`, retries a single invalid-evidence job once, and caps `ineligible` scores at `4.0` and `uncertain` scores at `7.0`.
   - `draft()` (`draft_jd_chars: 12000`, `score_threshold: 6.0`, `max_per_digest: 10`) generates `fit_summary`, `tailored_bullets`, `cover_note` (validated as first-person), `questions_to_ask`, and evidence-derived `gaps`.
   - Swappable `Provider` backends (`anthropic`, `gemini`, `groq`, `openai-compatible` / `openai` / `openai_compatible`, `ollama`) with preflight credential checks, 3-attempt retries, and a dev-only `--scorer keyword` stub.
6. **Inline-CSS Digest & SMTP Delivery (`jobhunt/digest.py`, `jobhunt/mailer.py`)**: Builds a dark-theme inline-CSS HTML email (`out/digest.html`) with a `Quick scan` ordered list, score badges, salary line, role/work-mode pills (`Intern`, `Apprentice`, `Trainee`, `Entry-Level`, `Part-Time`, `Bangalore`, `Remote`, `Hybrid`), board dates, eligibility status, requirement evidence, source counts/warnings, `Search incomplete` alerts when sources or screening partially fail, and safe `http`/`https` apply links. Sends via SMTP + `STARTTLS` with reconnect retry and refused-recipient checks.
7. **File-Locked Atomic Store & CSV Export (`jobhunt/store.py`)**: Persists `seen.json` (reading UTF-8, UTF-8 BOM, and legacy `cp1252`), protects writes with OS file locks (`msvcrt` / `fcntl`), merges concurrent on-disk updates, writes via temp file + `os.fsync` + atomic `os.replace`, and exports `out/tracker.csv`.
8. **CLI & Automated Daily Schedule (`jobhunt/cli.py`, `.github/workflows/daily.yml`)**: Rejects duplicate YAML keys on load (`_UniqueKeyLoader`), validates `profile.json` schemas, supports `--mock`, `--scorer`, `--no-draft`, `--refresh`, `--send`, `--internship`, and `--limit`, and runs automatically via GitHub Actions every day at **06:00 IST** (`cron: "30 0 * * *"`), carrying `seen.json` and `out/tracker.csv` across runs via `actions/cache`.

---

## Quick Start

### 1. Offline Smoke Run (30 seconds, no API key)

```bash
git clone <your-repo> && cd jobhunt
python -m venv .venv && .venv/Scripts/activate      # Windows
# python -m venv .venv && source .venv/bin/activate # macOS/Linux
pip install -r requirements.txt

python -m jobhunt run --mock --scorer keyword
```

`--mock` runs 12 bundled native-format postings (`jobhunt/mock.py`) across 4 mock boards through the real parsers with no network calls, and falls back to `profile.example.json` if `profile.json` does not exist. With the shipped `config.yaml`, you should see:

```text
[1/5] fetching boards
  [mock] 12 postings from 4 boards

[2/5] filtering
  prefilter: 12 -> 3 (dropped title=8 location=1 stale=0)
  eligible + deduped: 12 -> 3
  new since last run: 3

[3/5] screening 3 jobs (keyword stub — DEV ONLY)
  2 scored >= 6.0

[4/5] drafting kits for 2
  skipped (keyword scorer / --no-draft)

[5/5] digest
  wrote out\digest.html
  --send not passed, email skipped

funnel: 12 scanned -> 3 passed filters -> 3 new -> 2 in digest
subject: 2 jobs worth your time — 26 Dec 2026
tracker: {'tracked': 3, 'emailed': 0, 'applied': 0}  (out\tracker.csv)
```

With `allow_unstated_locations` (`bangalore`, `bengaluru`) enabled in `config.yaml`, the 3 Bangalore title+location matches (`acme-edge`, `novapay`, `quantstack`) pass through and `2` clear `score_threshold: 6.0` under the keyword stub — verifying the pipeline end-to-end. Open `out/digest.html` to preview the rendered digest.

> `--scorer keyword` is **dev-only** for pipeline verification. Never use it to evaluate real postings.

### 2. Configure Profile, Sources, and Filters

1. **Build `profile.json`** from a `.pdf` (Anthropic/Gemini native PDF support) or `.txt`/`.md` resume:
   ```bash
   cp .env.example .env      # add GEMINI_API_KEY (or ANTHROPIC_API_KEY / GROQ_API_KEY)
   python -m jobhunt profile --resume resume.pdf
   ```
   Review `profile.json` (gitignored) — especially `years_experience`, `seniority`, `education`, `target_titles`, and `core_skills`.

2. **Configure boards & feeds** in `companies.yaml` and `config.yaml`:
   - `companies.yaml` accepts `greenhouse`, `lever`, `ashby`, plus `workable`, `smartrecruiters`, and `recruitee` (enabled under `sources.extra_ats`).
   - `config.yaml` toggles `sources.feeds` (`remotive`, `himalayas`, `arbeitnow`), `filters`, `internship_filters`, `recognized_companies`, and LLM thresholds.
   - **No LinkedIn or Naukri:** neither offers a public unauthenticated API, and scraping violates their terms of service.

3. **Run the real pipeline**:
   ```bash
   python -m jobhunt run --limit 10         # preview digest (out/digest.html + out/tracker.csv)
   python -m jobhunt run --internship       # force internship_only + internship_filters overlay
   python -m jobhunt run --no-draft         # screen only, skip kit drafting
   python -m jobhunt run --refresh          # re-evaluate prior non-applied/non-emailed jobs
   python -m jobhunt run --send             # build and email the digest
   ```

4. **Track applications**:
   ```bash
   python -m jobhunt applied "greenhouse:stripe:5501001"
   python -m jobhunt stats
   ```

### 3. Providers & Automated Scheduling

Configure providers globally (`LLM_PROVIDER`) or per stage (`SCREEN_PROVIDER` / `DRAFT_PROVIDER` and `SCREEN_MODEL` / `DRAFT_MODEL`) in `.env` (loaded automatically without `python-dotenv`):

| Provider | Value | Key Env Var | PDF Resume | Built-in Defaults (`screen` / `draft`) |
|---|---|---|---|---|
| Anthropic | `anthropic` | `ANTHROPIC_API_KEY` | yes | `claude-haiku-4-5-20251001` / `claude-sonnet-5` |
| Google Gemini | `gemini` | `GEMINI_API_KEY` | yes | `gemini-3.5-flash-lite` / `gemini-3.6-flash` |
| Groq | `groq` | `GROQ_API_KEY` | no | `llama-3.3-70b-versatile` / `llama-3.3-70b-versatile` |
| OpenAI-compatible | `openai-compatible` (`openai`, `openai_compatible`) | `GROQ_API_KEY` + `LLM_BASE_URL` | no | `gpt-4o-mini` / `gpt-4o` |
| Ollama | `ollama` | none (`OLLAMA_HOST`) | no | `llama3.1` / `llama3.1` |

For automated runs at **06:00 IST every day**, enable [`.github/workflows/daily.yml`](.github/workflows/daily.yml) in your fork and set:
- **Secrets**: `PROFILE_JSON`, `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` / `GROQ_API_KEY`, `SMTP_USER`, `SMTP_PASS` (Gmail [App Password](https://myaccount.google.com/apppasswords)), `MAIL_TO`, and optional `SMTP_HOST` / `SMTP_PORT`.
- **Variables** (optional): `LLM_PROVIDER`, `SCREEN_PROVIDER`, `DRAFT_PROVIDER`, `SCREEN_MODEL`, `DRAFT_MODEL`.

---

## Repository Layout

```text
jobhunt/
  __init__.py       Package version (1.0.0)
  __main__.py       `python -m jobhunt` entry point
  cli.py            Subcommands (profile, run, applied, stats), YAML & profile validation
  fetch.py          Job dataclass, strip_html, 6 ATS parsers, 3 feed parsers, retries
  prefilter.py      Title/location/timezone/age/pay/company gates + 3-tier dedupe_jobs
  matching.py       prioritize() — career-level, target-title overlap & company turns
  requirements.py   extract_requirements() — deterministic JD requirement extraction
  providers.py      Provider interface + 5 backends with preflight & retry handling
  llm.py            build_profile(), screen() with evidence checks, draft(), keyword_screen()
  digest.py         Inline-CSS HTML digest builder with Quick scan, pills & source stats
  mailer.py         SMTP + STARTTLS delivery with connection retry
  store.py          File-locked atomic seen.json persistence & out/tracker.csv export
  mock.py           12 native-format fixtures across 4 mock boards
config.yaml         Filters, internship_filters, LLM thresholds, paths, sources, recognized_companies
companies.yaml      145 ATS boards (Greenhouse, Ashby, Lever, SmartRecruiters, Recruitee)
.github/workflows/  daily.yml (06:00 IST daily digest) + test.yml (offline pytest CI)
tests/              394 zero-network tests across 11 test files
```

---

## Running Verification Tests

Run the full **394-test** offline suite (no network, no API key required):

```bash
python -m pytest tests -q
```

Verbose run:

```bash
python -m pytest -v
```

[`.github/workflows/test.yml`](.github/workflows/test.yml) runs `pytest` automatically across Python `3.11` and `3.12` on pushes/PRs to `main` and manual dispatch.

---

## Local Web UI (Scaffold)

Run the FastAPI backend (`127.0.0.1:8000`) and Vite React frontend (`127.0.0.1:5173`) in two terminals:

```bash
# Terminal 1 — Backend API
pip install -r requirements.txt
uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

```bash
# Terminal 2 — Frontend UI
cd frontend
npm install
npm run dev
```

Health check: `http://127.0.0.1:8000/api/health` → `{"status": "ok"}`.
