# Job Scout (`jobhunt`)

**Deterministic job discovery. Evidence-grounded screening. Inspectable application kits.**

Job Scout polls public ATS APIs and no-key job feeds, filters postings before spending a token, scores surviving roles against your profile with quoted requirement evidence, drafts tailored application kits, and serves a local React + FastAPI dashboard with encrypted GitHub Actions sync. **It never submits an application** — it finds, filters, ranks, and drafts while you stay in control.

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square)
![React and TypeScript](https://img.shields.io/badge/React-TypeScript-20272B?style=flat-square)
![FastAPI](https://img.shields.io/badge/API-FastAPI-20272B?style=flat-square)
![License](https://img.shields.io/badge/Human--in--the--Loop-Never%20Auto--Applies-84CC16?style=flat-square)

[Quick start](#quick-start) · [Architecture](#architecture) · [Providers & CI Sync](#providers--encrypted-ci-sync) · [Verification](#verification-and-current-limits) · [Setup Guide](SETUP.md)

![Job Scout Dashboard in Light Mode showing sample pipeline funnel metrics and ranked entry-level matches](docs/images/dashboard-light.png)

*The local React dashboard (`1440×900`) in Light mode rendered with offline sample data. Real local mode reads your `profile.json`, `config.yaml`, `companies.yaml`, and `seen.json` with zero secrets or profile data stored in `localStorage`.*

---

## What it does

| Capability | Implementation |
| --- | --- |
| Multi-source ingestion | Polls **6 public ATS APIs** (`greenhouse`, `lever`, `ashby`, `workable`, `smartrecruiters`, `recruitee`) and **3 no-key feeds** (`remotive`, `himalayas`, `arbeitnow`) across **145** configured boards with retries and pure parsers. |
| Zero-token prefiltering | Deterministic regex title gates (`include_titles` / `exclude_titles`), `internship_only`, location/remote/timezone rules (`UTC+5:30`), `max_age_days`, INR stipend/annual pay floors, and `recognized_companies` filtering. |
| Cross-source deduplication | Three-tier dedupe by `job_id`, normalized URL (`https`, tracking params stripped, SPA `#/...` preserved), and `(company, title, location)` across distinct boards/feeds. |
| Evidence-checked screening | Extracts JD requirements (`extract_requirements`), verifies quoted JD + profile evidence (`CANDIDATE FACTS`), caps `ineligible`/`uncertain` scores, and drafts first-person `cover_note`, `tailored_bullets`, and `questions_to_ask`. |
| Local web dashboard | React + TypeScript + Tailwind UI paired with a `127.0.0.1` FastAPI bridge (`api/`): Setup Wizard, Jobs split-pane evidence matrix, Kanban Application Tracker, live pipeline runner, and config/profile editors with `out/backups/`. |
| Encrypted CI sync | Runs daily at **06:00 IST** via GitHub Actions, encrypts `seen.json` with Fernet (`SYNC_ENCRYPTION_KEY`) into `seen.json.enc`, and merges CI drafts locally via `gh` without overwriting local `status`, `applied`, `applied_on`, or `notes`. |

---

## Quick start

### 1. Install

Use **Python 3.11+** and **Node.js 20+** (`Node.js 22+` / `24 LTS` supported). Commands below use PowerShell from the repository root.

```powershell
git clone https://github.com/nivedpatel1403/Job-Scout.git
cd Job-Scout
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Keep `.env`, `profile.json`, and `seen.json` local (all three are gitignored alongside `out/`).

### 2. Try an offline smoke run — no API key required

```powershell
.\.venv\Scripts\python.exe -m jobhunt run --mock --scorer keyword
```

`--mock` runs 12 bundled native-format postings (`jobhunt/mock.py`) through the real parsers, prefilter, dedupe, and atomic `seen.json` + `out/tracker.csv` store with zero network calls.

> `--scorer keyword` is **dev-only** for offline pipeline verification. Use an LLM provider (`gemini`, `anthropic`, `groq`, `openai-compatible`, or `ollama`) for real job evaluation.

### 3. Open the React dashboard

Install frontend dependencies once (if not already installed):

```powershell
cd frontend
npm ci
cd ..
```

Start both the FastAPI backend (`127.0.0.1:8000`) and Vite frontend (`127.0.0.1:5173`) in one command from the repository root (add `--open` to launch your browser automatically):

```powershell
.\.venv\Scripts\python.exe -m jobhunt ui
```

Or run them in two separate terminals:

```powershell
# Terminal 1 (backend)
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 (frontend)
cd frontend
npm run dev -- --host 127.0.0.1
```

Open [the dashboard](http://127.0.0.1:5173), [the 5-step setup wizard](http://127.0.0.1:5173/setup), or [the FastAPI health check](http://127.0.0.1:8000/api/health).

![Setup Wizard Step 2 showing resume upload and extracted profile preview](docs/images/setup-wizard-light.png)

*First-time onboarding wizard (`/setup`): configure AI provider `.env` keys, parse your `.pdf`/`.txt`/`.md` resume into `profile.json`, tune salary/location preferences, and optionally test SMTP.*

---

## Architecture

```mermaid
flowchart TD
    UI["React Dashboard + Setup Wizard (127.0.0.1:5173)"] <-->|REST + SSE| API["FastAPI Bridge (127.0.0.1:8000)"]
    CLI["CLI (python -m jobhunt)"] --> PIPE["Fetch -> Prefilter -> Dedupe -> Prioritize"]
    API --> PIPE
    PIPE --> LLM["Evidence Screening & Kit Drafting (providers.py)"]
    LLM --> STORE["Atomic Store (seen.json + out/tracker.csv)"]
    LLM --> DIGEST["Inline-CSS Digest + STARTTLS Mailer (out/digest.html)"]
    CI["GitHub Actions (daily.yml @ 06:00 IST)"] -->|Fernet seen.json.enc| SYNC["Sync from CI (gh CLI + SYNC_ENCRYPTION_KEY)"]
    SYNC -->|Preserves local status & notes| STORE
```

---

## Dark & Light Themes

![Job Scout Dashboard in Dark Mode](docs/images/dashboard-dark.png)

*Dark mode mirrors the Light surface hierarchy with near-black sage glassmorphism, soft raised elevation, and WCAG-readable contrast (`jobscout_theme` in `localStorage`).*

---

## Providers & Encrypted CI Sync

Configure providers globally (`LLM_PROVIDER`) or per stage (`SCREEN_PROVIDER` / `DRAFT_PROVIDER` and `SCREEN_MODEL` / `DRAFT_MODEL`) in `.env`:

| Provider | Value | Key Env Var | PDF Resume | Built-in Defaults (`screen` / `draft`) |
|---|---|---|---|---|
| Anthropic | `anthropic` | `ANTHROPIC_API_KEY` | yes | `claude-haiku-4-5-20251001` / `claude-sonnet-5` |
| Google Gemini | `gemini` | `GEMINI_API_KEY` | yes | `gemini-3.5-flash-lite` / `gemini-3.6-flash` |
| Groq | `groq` | `GROQ_API_KEY` | no | `llama-3.3-70b-versatile` / `llama-3.3-70b-versatile` |
| OpenAI-compatible | `openai-compatible` | `GROQ_API_KEY` + `LLM_BASE_URL` | no | `gpt-4o-mini` / `gpt-4o` |
| Ollama | `ollama` | none (`OLLAMA_HOST`) | no | `llama3.1` / `llama3.1` |

For daily **06:00 IST** automation via [`.github/workflows/daily.yml`](.github/workflows/daily.yml):

1. Set repository secrets: `PROFILE_JSON`, your LLM key (`GEMINI_API_KEY` / `ANTHROPIC_API_KEY` / `GROQ_API_KEY`), SMTP credentials (`SMTP_USER`, `SMTP_PASS`, `MAIL_TO`), and `SYNC_ENCRYPTION_KEY`.
2. Put the same `SYNC_ENCRYPTION_KEY` in your local `.env`.
3. CI encrypts `seen.json` into `seen.json.enc` (`store-<run_number>` artifact) — no unencrypted personal digest, CSV, or `seen.json` artifact is uploaded on public repositories.
4. Click **Sync from CI** in the dashboard to download, decrypt, and merge CI drafts into local `seen.json` cleanly.

---

## Verification and Current Limits

- **Local backend & pipeline suite:** `419` tests passing (`.venv\Scripts\python.exe -m pytest tests -q`), covering ATS parsing, prefiltering, dedupe, evidence validation, atomic `Store`, FastAPI `Host`/`Origin` enforcement, secret-free provider health, `.env`/`config.yaml` backups, idempotent CI sync, and unchanged local data on corrupt/failed sync.
- **Local frontend suite & build:** `9` Vitest files (`14` tests) and `tsc -b && vite build` passing.
- **Platform scope:** Polls public unauthenticated ATS APIs and no-key feeds only. LinkedIn and Naukri are intentionally excluded (no unauthenticated public APIs).
- **Security boundary:** Backend enforces `127.0.0.1` / `localhost` `Host` & `Origin` checks, writes timestamped backups under `out/backups/` before modifying `.env`, `config.yaml`, `companies.yaml`, or `profile.json`, and never returns secret keys or SMTP passwords to the browser.

---

## Development Checks

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

From `frontend/`:

```powershell
npm test
npm run build
```

---

## Key Files

| Path | Purpose |
| --- | --- |
| [`jobhunt/`](jobhunt) | Core pipeline (`fetch.py`, `prefilter.py`, `matching.py`, `requirements.py`, `llm.py`, `providers.py`, `digest.py`, `mailer.py`, `store.py`, `sync_crypto.py`, `cli.py`). |
| [`api/`](api) | FastAPI local bridge (`main.py`, `storage.py`, `routes_jobs.py`, `routes_runs.py`, `routes_config.py`). |
| [`frontend/`](frontend) | React + TypeScript + Vite + Tailwind web dashboard (`14` component/page tests). |
| [`config.yaml`](config.yaml) | Regex filters, location/remote rules, INR pay floors, LLM thresholds, and source toggles. |
| [`companies.yaml`](companies.yaml) | 145 public ATS boards across Greenhouse, Ashby, Lever, SmartRecruiters, and Recruitee. |
| [`.github/workflows/`](.github/workflows) | [`daily.yml`](.github/workflows/daily.yml) (06:00 IST digest + encrypted store) and [`test.yml`](.github/workflows/test.yml) (CI pytest). |
| [`SETUP.md`](SETUP.md) | Step-by-step beginner setup guide. |
